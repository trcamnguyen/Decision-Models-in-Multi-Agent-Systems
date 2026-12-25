"""Run ToolSandbox's original single-agent loop with a shared OpenRouter model."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from dotenv import load_dotenv
from openai import NOT_GIVEN, OpenAI, OpenAIError
from openai.types.chat import ChatCompletion
from tool_sandbox.common.execution_context import DatabaseNamespace, RoleType, get_current_context
from tool_sandbox.common.message_conversion import python_code_to_openai_tool_call
from tool_sandbox.common.utils import all_logging_disabled
from tool_sandbox.roles.execution_environment import ExecutionEnvironment
import yaml

from . import UPSTREAM_REVISION
from .evaluator import aggregate
from .official import RAPID_API_TOOLS, installed_revision, load_named_scenarios

try:
    import langchain_core.pydantic_v1  # noqa: F401
except ModuleNotFoundError as exc:
    if exc.name != "langchain_core.pydantic_v1":
        raise
    # ToolSandbox imports BaseModel from LangChain's former Pydantic v1 alias.
    from pydantic import v1

    sys.modules["langchain_core.pydantic_v1"] = v1

from tool_sandbox.roles.openai_api_agent import OpenAIAPIAgent
from tool_sandbox.roles.openai_api_user import OpenAIAPIUser


class InvalidRoleOutput(ValueError):
    """The model did not supply a response accepted by the upstream role."""


class OpenRouterRole:
    def __init__(self, client: OpenAI, config: dict, role: str):
        self.client = client
        self.config = config
        self.role = role
        self.requests: list[dict] = []
        self.call_number = 0

    def model_inference(self, openai_messages, openai_tools) -> ChatCompletion:
        # OpenRouter uses opaque IDs. Upstream also uses each ID as a Python
        # variable prefix, so the rewritten ID must reach both sides of the bus.
        tools = list(openai_tools) if openai_tools is not NOT_GIVEN else []
        started = time.monotonic()
        with all_logging_disabled():
            response = self.client.chat.completions.create(
                model=self.config["model"],
                messages=openai_messages,
                tools=tools or NOT_GIVEN,
                temperature=self.config["temperature"],
                top_p=self.config["top_p"],
                max_tokens=self.config["output_caps"][self.role],
                extra_body=self.config["extra_body"],
            )
        data = response.usage.model_dump() if response.usage else {}
        self.requests.append({
            "role": self.role,
            "model": response.model,
            "provider": getattr(response, "provider", None),
            "response_id": response.id,
            "finish_reason": response.choices[0].finish_reason if response.choices else None,
            "input_tokens": data.get("prompt_tokens"),
            "output_tokens": data.get("completion_tokens"),
            "cost_usd": data.get("cost"),
            "seconds": time.monotonic() - started,
        })
        if not response.choices:
            raise InvalidRoleOutput(f"{self.role}: missing choice")
        message = response.choices[0].message
        message.tool_calls = message.tool_calls or None
        if message.tool_calls is None and message.content is None:
            raise InvalidRoleOutput(f"{self.role}: missing text and tool calls")
        allowed = {tool["function"]["name"] for tool in tools}
        for call in message.tool_calls or ():
            if call.type != "function" or call.function.name not in allowed:
                raise InvalidRoleOutput(f"{self.role}: tool unavailable: {call.model_dump()}")
            try:
                arguments = json.loads(call.function.arguments)
            except (TypeError, ValueError) as exc:
                raise InvalidRoleOutput(f"{self.role}: invalid tool arguments") from exc
            if not isinstance(arguments, dict):
                raise InvalidRoleOutput(f"{self.role}: tool arguments must be a JSON object")
            self.call_number += 1
            call.id = f"call_{self.role}_{self.call_number:04d}"
        return response


class PaperAgent(OpenRouterRole, OpenAIAPIAgent):
    pass


class PaperUser(OpenRouterRole, OpenAIAPIUser):
    pass


def _write_json(path: Path, value: dict) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")
    temporary.replace(path)


def _public_trace(context, initial_index: int) -> dict:
    db = context.get_database(DatabaseNamespace.SANDBOX, drop_sandbox_message_index=False,
                              get_all_history_snapshots=True)
    dialogue, tools, pending = [], [], {}
    for row in db.to_dicts():
        sender, recipient = row["sender"], row["recipient"]
        if row["visible_to"] == [RoleType.USER] and row["sandbox_message_index"] <= initial_index:
            continue
        if (sender, recipient) in ((RoleType.USER, RoleType.AGENT), (RoleType.AGENT, RoleType.USER)):
            dialogue.append({"role": sender, "content": row["content"]})
        if sender == RoleType.AGENT and recipient == RoleType.EXECUTION_ENVIRONMENT:
            call = python_code_to_openai_tool_call(row["content"], row["openai_function_name"])
            event = {"tool": call.function.name, "arguments": json.loads(call.function.arguments),
                     "message_index": row["sandbox_message_index"]}
            pending[call.id] = event
            tools.append(event)
        if sender == RoleType.EXECUTION_ENVIRONMENT and row["openai_tool_call_id"] in pending:
            pending[row["openai_tool_call_id"]].update(
                result=row["content"], error=row["tool_call_exception"], tool_trace=row["tool_trace"])
    return {"dialogue": dialogue, "tool_events": tools, "messages_added": db.height - initial_index - 1,
            "conversation_active": db["conversation_active"][-1]}


_config: dict
_scenarios: dict
_client: OpenAI


def _initialize(config: dict) -> None:
    global _config, _scenarios, _client
    _config = config
    _scenarios = load_named_scenarios(config["seed"])
    _client = OpenAI(base_url=config["base_url"], api_key=os.environ[config["api_key_env"]],
                     timeout=config["request_timeout_seconds"])


def _episode(task_id: str, output: Path) -> str:
    scenario = _scenarios[task_id]
    initial_index = scenario.starting_context.max_sandbox_message_index
    agent = PaperAgent(_client, _config, "agent")
    user = PaperUser(_client, _config, "user")
    roles = {RoleType.AGENT: agent, RoleType.USER: user, RoleType.EXECUTION_ENVIRONMENT: ExecutionEnvironment()}
    started = time.monotonic()
    error = None
    try:
        outcome = scenario.play_and_evaluate(roles, output, task_id)
    except InvalidRoleOutput as exc:
        error = str(exc)[:800]
        metrics = dict(similarity=0.0, milestone_similarity=0.0, minefield_similarity=0.0,
                       turn_count=scenario.max_messages)
    except OpenAIError as exc:
        _write_json(output / "episodes" / f"{task_id}.error.json", {
            "task_id": task_id, "type": type(exc).__name__, "status": getattr(exc, "status_code", None),
            "message": str(exc)[:500],
        })
        return "provider_error"
    else:
        evaluation = outcome.evaluation_result
        metrics = {key: getattr(evaluation, key) for key in (
            "similarity", "milestone_similarity", "minefield_similarity", "turn_count")}
    trace = _public_trace(get_current_context(), initial_index)
    if error:
        termination = "invalid_role_output"
    elif trace["conversation_active"]:
        termination = "message_budget"
    else:
        termination = "user_end_conversation"
    metrics["solve_seconds"] = time.monotonic() - started
    _write_json(output / "episodes" / f"{task_id}.json", {
        "task_id": task_id, "categories": [str(category) for category in scenario.categories],
        "termination": termination, "error": error, "native_message_budget": scenario.max_messages,
        "metrics": metrics, "requests": agent.requests + user.requests, **trace,
    })
    return termination


def _summary(output: Path, ids: list[str]) -> dict:
    paths = {task: output / "episodes" / f"{task}.json" for task in ids}
    rows = [json.loads(path.read_text(encoding="utf-8")) for path in paths.values() if path.is_file()]
    summary = aggregate([row["metrics"] for row in rows])
    summary["pending"] = [task for task, path in paths.items() if not path.is_file()]
    summary["termination"] = {key: sum(row["termination"] == key for row in rows)
                              for key in ("user_end_conversation", "message_budget", "invalid_role_output")}
    summary["mean_agent_tool_calls"] = sum(len(row["tool_events"]) for row in rows) / len(rows) if rows else None
    summary["similarity_exact_one"] = sum(row["metrics"]["similarity"] == 1 for row in rows)
    summary["milestone_similarity_exact_one"] = sum(row["metrics"]["milestone_similarity"] == 1 for row in rows)
    for role in ("agent", "user"):
        requests = [request for row in rows for request in row["requests"] if request["role"] == role]
        summary[role] = {key: sum(request[key] or 0 for request in requests)
                         for key in ("input_tokens", "output_tokens", "cost_usd")}
        summary[role].update(requests=len(requests), costs_missing=sum(r["cost_usd"] is None for r in requests))
    _write_json(output / "summary.json", summary)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--task", action="append", help="Run the selected scenario IDs with the same run metadata.")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("--workers must be positive")
    os.environ.setdefault("POLARS_MAX_THREADS", "2")
    load_dotenv(Path.cwd() / ".env", override=False)
    load_dotenv(Path.cwd().parent / ".env", override=False)
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    if config["upstream_revision"] != UPSTREAM_REVISION or installed_revision() != UPSTREAM_REVISION:
        parser.error(f"ToolSandbox must be installed at {UPSTREAM_REVISION}")
    manifest_path = args.config.parent / config["manifest"]
    manifest_bytes = manifest_path.read_bytes()
    manifest = json.loads(manifest_bytes)
    if manifest["seed"] != config["seed"] or any(
        "NO_DISTRACTION_TOOLS" not in item["categories"] for item in manifest["episodes"]
    ):
        parser.error("The manifest must use the configured seed and contain only 0 DT scenarios")
    if not os.getenv(config["api_key_env"]):
        parser.error(f"Missing {config['api_key_env']}")
    if any(RAPID_API_TOOLS.intersection(item["required_tools"]) for item in manifest["episodes"]) and not os.getenv("RAPID_API_KEY"):
        parser.error("RAPID_API_KEY is required by the manifest")
    ids = [item["task_id"] for item in manifest["episodes"]]
    requested = set(args.task or ids)
    if not requested.issubset(ids):
        parser.error(f"Unknown task IDs: {sorted(requested.difference(ids))}")
    output = args.output.resolve()
    metadata = {"config": config, "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
                "adapter_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    if output.exists():
        if not args.resume or json.loads((output / "run.json").read_text(encoding="utf-8")) != metadata:
            parser.error("Existing run requires --resume and an identical config, manifest and adapter")
    else:
        (output / "episodes").mkdir(parents=True)
        _write_json(output / "run.json", metadata)
    pending = [task for task in ids if task in requested and not (output / "episodes" / f"{task}.json").is_file()]
    print(f"Starting {len(pending)} scenarios with {args.workers} worker(s) at {output}", flush=True)
    with ProcessPoolExecutor(max_workers=args.workers, initializer=_initialize, initargs=(config,)) as executor:
        jobs = {executor.submit(_episode, task, output): task for task in pending}
        for index, future in enumerate(as_completed(jobs), 1):
            print(f"[{index}/{len(pending)}] {jobs[future]}: {future.result()}", flush=True)
    summary = _summary(output, ids)
    print(f"Saved {summary['episodes']}/{len(ids)} scenarios to {output / 'summary.json'}", flush=True)
    return int(bool(requested.intersection(summary["pending"])))


if __name__ == "__main__":
    raise SystemExit(main())
