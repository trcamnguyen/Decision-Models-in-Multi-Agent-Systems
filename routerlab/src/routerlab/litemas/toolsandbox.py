"""LiteMAS v1 on the native ToolSandbox dispatcher. Never patch the global client."""
import json
import time
from pathlib import Path
from dataclasses import asdict, replace

from ..apibank.workflow import parse_review
from ..config import DecisionModelConfig
from ..decision_models import DecisionContract, build_decision_adapter
from ..toolsandbox import workflow as native
from ..toolsandbox.config import load_config, validate
from ..toolsandbox.contracts import ACTIONS, ROUTED_ROLES
from ..toolsandbox.policies import TypedPolicy, GenerativePolicy
from .core import MAX_REVISIONS, Mode, Session, native_draft, parameters

CRITERIA = ("Check the proposed tool batch or report against the visible request, tool schemas, "
            "previous observations and remaining dispatch. Treat proposals as unexecuted. "
            "Check prerequisites, unsupported claims and unintended repeated effects.")
SCREEN = DecisionContract("screen", CRITERIA, (
    ("PASS", "Release this proposal."), ("ESCALATE", "Ask for independent review.")))
REVIEW = (CRITERIA + ' Return only {"verdict":"ACCEPT","feedback":""} or '
          '{"verdict":"REVISE","feedback":"concrete correction"}. Do not choose a role.')


class Withdrawal(Exception):
    pass


def official_config(router_model, *, kind="decision_model"):
    """Derive the routed v1 profile from the pinned cap-7 worker and user settings."""
    path = Path(__file__).resolve().parents[3] / "configs/toolsandbox/official_single_cap7.yaml"
    config = load_config(path)
    config["run_name"] = "litemas_v1"
    config["workflow"].pop("single_agent_dispatch_cap")
    config["workflow"].update(method="e3",router=kind,router_state="evidence_only")
    config["router_model"] = dict(router_model)
    config["retry"]["max_episode_retries"] = 0
    validate(config)
    return config


def _add(target, usage):
    for key in ("input_tokens", "output_tokens", "cost_usd"):
        value = usage.get(key)
        target[key] = None if value is None or target.get(key, 0) is None else target.get(key, 0) + value


class Controller:
    def __init__(self, config, mode, route, screen, reviewer):
        self.session = Session(mode)
        self.route = route
        self.screen = screen
        self.reviewer = reviewer
        self.config = config
        self.state = None
        self.role = None
        self.drafts = []
        self.revisions = 0
        self.usage = {k: {} for k in ("expert", "reviewer", "screen", "route")}
        self.withdrawn = False
        self.checks = []

    def project(self, stage, state):
        remaining = self.config["budget"]["max_executor_steps"] - self.state.executor_steps
        return self.session.project(stage, state, self.drafts, remaining, self.revisions)

    def select(self, payload, state, deadline):
        self.state = state
        request = self.project("next_action", {k:v for k,v in payload.items() if k != "task_id"})
        result = self.route.select(request, state, deadline)
        _add(self.usage["route"], result["usage"])
        if not result["valid"] or any(result.get("metadata", {}).get(k)
                                       for k in ("refusal", "input_truncated", "state_tokens_dropped")):
            raise ValueError("Incomplete route")
        self.role = result["action"]
        self.session.record("next_action", request, self.role, ACTIONS)
        return result

    def worker(self, client, messages, options):
        deadline = options["deadline"]
        messages = list(messages)
        # Scenario names can describe the solution. Keep them in evaluation logs only.
        payload = json.loads(messages[1]["content"])
        payload.pop("task_id", None)
        messages[1] = dict(messages[1], content=json.dumps(payload, ensure_ascii=False))
        self.drafts = []
        self.revisions = 0
        total = {}
        while True:
            response = client.call(messages, **options)
            _add(self.usage["expert"], response["usage"])
            native._add_usage(total, response["usage"])
            if self.session.mode == Mode.ROUTING:
                return response
            tools = options.get("tools") or []
            calls = response["tool_calls"]
            proposal = dict(author=self.role, calls=calls, text=response["text"])
            failures = [dict(name=e.get("agent_facing_tool",e["tool"]), arguments=e["arguments"]) for e in self.state.tool_events
                        if e.get("error") and "arguments" in e]
            draft = native_draft(self.role, calls, parameters(tools), failures, text=response["text"])
            self.drafts.append(draft)
            evidence = dict(messages=messages, available_tools=tools, unexecuted_proposal=proposal)
            request = self.project("screen", evidence)
            choice, usage = self.screen(request, deadline)
            _add(self.usage["screen"], usage)
            self.session.record("screen", request, choice, dict(SCREEN.options))
            check = dict(proposal=proposal, choice=choice, screen_usage=usage,
                         expert_usage=response["usage"])
            self.checks.append(check)
            if choice == "PASS":
                return dict(response, usage=total)
            review = self.reviewer.call(
                [dict(role="system", content=REVIEW),
                 dict(role="user", content=json.dumps(evidence, ensure_ascii=False))],
                deadline=deadline, timeout=self.config["requests"]["executor_timeout_seconds"],
                max_tokens=512, tools=None, response_format={"type":"json_object"})
            self.session.reviews += 1
            _add(self.usage["reviewer"], review["usage"])
            check.update(review_raw=review["text"], review_usage=review["usage"])
            verdict, feedback = parse_review(review["text"])
            if verdict == "ACCEPT":
                return dict(response, usage=total)
            self.revisions += 1
            if self.revisions > MAX_REVISIONS:
                self.withdrawn = True
                raise Withdrawal("revision_limit")
            # No unpaired assistant tool calls or private notes enter the native transcript.
            messages = [*messages, dict(role="user", content="Private review of an unexecuted draft. "
                        "Revise your proposal. This is not a user request or tool observation. " +
                        json.dumps(dict(proposal=proposal, feedback=feedback), ensure_ascii=False))]


class Worker:
    def __init__(self, controller, client):
        self.controller = controller
        self.client = client

    def call(self, messages, **kwargs):
        return self.controller.worker(self.client, messages, kwargs)


def policies(config, router_client=None):
    if config["workflow"]["router"] == "decision_model":
        route = TypedPolicy(config)
        model, adapter = build_decision_adapter(DecisionModelConfig(**config["router_model"]), contract=SCREEN)

        def screen(request, deadline):
            timeout = min(config["requests"]["router_timeout_seconds"], deadline-time.monotonic())
            if timeout <= 0:
                raise TimeoutError("Screen deadline exceeded")
            adapter.model = replace(model, timeout_seconds=timeout)
            result = adapter.decide(request)
            if any(result.metadata.get(k) for k in ("refusal","input_truncated","state_tokens_dropped")):
                raise ValueError("Incomplete screen")
            return result.choice, asdict(result.usage)
    elif config["workflow"]["router"] == "model" and router_client is not None:
        route = GenerativePolicy(router_client, config)

        def screen(request, deadline):
            result = router_client.call([
                dict(role="system", content=CRITERIA + ' Return only {"action":"PASS"} or {"action":"ESCALATE"}.'),
                dict(role="user", content=json.dumps(request, ensure_ascii=False))],
                max_tokens=config["output_caps"]["router"], deadline=deadline,
                timeout=config["requests"]["router_timeout_seconds"])
            return json.loads(result["text"])["action"], result["usage"]
    else:
        raise ValueError("Expected a decision adapter or a generative router client")
    return route, screen


def run_episode(spec, scenarios, config, clients, mode, *, reviewer=None, router_client=None, adapters=None):
    """Same input and public/private split as workflow.run_episode. Supply a separate reviewer client."""
    wf = config["workflow"]
    if wf["method"] != "e3" or wf.get("fill_read_reply") or wf.get("routing_review"):
        raise ValueError("LiteMAS requires e3 without an additional reply filler or routing review")
    if Mode(mode) != Mode.ROUTING and reviewer is None:
        raise ValueError("Missing reviewer")
    route, screen = adapters or policies(config, router_client)
    control = Controller(config, mode, route, screen, reviewer)
    workers = dict(clients)
    pool = dict(config["expert_pool"])
    for role in ROUTED_ROLES:
        alias = "litemas_worker_" + role
        if alias in workers:
            raise ValueError("Reserved worker alias")
        workers[alias] = Worker(control, clients[pool[role]])
        pool[role] = alias
    models = dict(config["models"])
    for role in ROUTED_ROLES:
        models[pool[role]] = models[config["expert_pool"][role]]
    public, private = native.run_episode(spec, scenarios, dict(config, models=models, expert_pool=pool),
                                         workers, control)
    if control.withdrawn:
        public["termination_reason"] = "revision_limit"
        public["trajectory"][-1].pop("executor_error", None)
        public["trajectory"][-1]["withdrawn"] = True
    public["framework"] = dict(control.session.trace(), checks=control.checks, usage=control.usage)
    # Dispatch failures may have no completed executor usage. Rebuild totals from received responses.
    usage = {k:v for k,v in public["usage"].items() if k.startswith("user_simulator_")}
    for group in control.usage.values():
        if group:
            _add(usage, group)
    public["usage"] = usage
    return public, private
