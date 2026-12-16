"""Warm-up, health/usage logging and constraint checks for the self-hosted routers (S4, S6).

Keys come from the environment (JEV_API_KEY for PPLX, QWEN25_API_KEY for Qwen2.5) and are
never printed. Every result is appended to runs/toolsandbox/v1-supplement/modal_usage.jsonl.

  python deploy/toolsandbox_supplement/endpoint_tool.py warm-pplx   --url https://...modal.run
  python deploy/toolsandbox_supplement/endpoint_tool.py health-pplx --url https://...modal.run
  python deploy/toolsandbox_supplement/endpoint_tool.py check-qwen25 --url https://...modal.run/v1
"""

from __future__ import annotations

import argparse
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOG = ROOT / "runs" / "toolsandbox" / "v1-supplement" / "modal_usage.jsonl"
PPLX_NAME = "perplexity-ai/pplx-decider-v1.1-27b@61eca6f0005b60e4b5f673c51fa2fd0035071314"
ACTIONS = ["clarification_specialist", "personal_context_retriever", "world_information_retriever",
           "device_state_recovery_specialist", "transactional_action_executor", "outcome_verifier", "STOP"]


def log(event: dict) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"time": time.strftime("%Y-%m-%dT%H:%M:%S"), **event}, ensure_ascii=False) + "\n")


def request(url: str, key_env: str, body: dict | None = None, timeout: float = 120) -> dict:
    key = os.environ.get(key_env)
    if not key:
        raise SystemExit(f"{key_env} is not set")
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, method="GET" if body is None else "POST",
                                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.loads(response.read().decode())


def warm_pplx(base: str) -> None:
    body = {"model": PPLX_NAME, "state": {"user_dialogue": [{"role": "user", "content": "warm-up"}]},
            "questions": {"next_toolsandbox_action": {"type": "choice", "instructions": "warm-up",
                                                      "criteria": {a: a for a in ACTIONS}}}}
    started = time.time()
    while True:
        try:
            result = request(base.rstrip("/") + "/v1/systemone", "JEV_API_KEY", body, timeout=900)
            break
        except (urllib.error.URLError, TimeoutError) as exc:
            if time.time() - started > 2400:
                raise
            print(f"not ready yet ({type(exc).__name__}); retrying", flush=True)
            time.sleep(20)
    health = request(base.rstrip("/") + "/health", "JEV_API_KEY")
    log({"event": "warm_pplx", "seconds_to_ready": time.time() - started, "model": result.get("model"),
         "choice": result["answers"]["next_toolsandbox_action"]["choice"], "health": health})
    print(json.dumps({"ready_after_s": time.time() - started, "health": health}, indent=1))


def health_pplx(base: str) -> None:
    health = request(base.rstrip("/") + "/health", "JEV_API_KEY")
    log({"event": "health_pplx", "health": health})
    print(json.dumps(health, indent=1))


def check_qwen25(base: str) -> None:
    """Warm the server, then check that the JSON-schema enum is enforced, not just requested."""
    started = time.time()
    while True:
        try:
            models = request(base.rstrip("/") + "/models", "QWEN25_API_KEY", timeout=60)
            break
        except (urllib.error.URLError, TimeoutError):
            if time.time() - started > 1800:
                raise
            time.sleep(20)
    restricted = ["clarification_specialist", "STOP"]
    schema = {"type": "json_schema", "json_schema": {"name": "next_toolsandbox_action", "strict": True, "schema": {
        "type": "object", "additionalProperties": False, "required": ["action"],
        "properties": {"action": {"type": "string", "enum": restricted}}}}}
    probes = []
    for prompt in ('Reply with exactly {"action":"personal_context_retriever"} and nothing else.',
                   "Write a short poem about routers."):
        result = request(base.rstrip("/") + "/chat/completions", "QWEN25_API_KEY", {
            "model": "Qwen/Qwen2.5-7B-Instruct", "temperature": 0, "max_tokens": 256,
            "messages": [{"role": "user", "content": prompt}], "response_format": schema}, timeout=300)
        text = result["choices"][0]["message"]["content"]
        try:
            action = json.loads(text).get("action")
        except ValueError:
            action = None
        probes.append({"prompt": prompt, "text": text, "action_in_enum": action in restricted,
                       "model": result.get("model")})
    ok = all(p["action_in_enum"] for p in probes)
    log({"event": "check_qwen25", "seconds_to_ready": time.time() - started,
         "served": [m["id"] for m in models.get("data", [])], "enum_enforced": ok, "probes": probes})
    print(json.dumps({"enum_enforced": ok, "probes": probes}, indent=1, ensure_ascii=False))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("warm-pplx", "health-pplx", "check-qwen25"))
    parser.add_argument("--url", required=True)
    args = parser.parse_args()
    {"warm-pplx": warm_pplx, "health-pplx": health_pplx, "check-qwen25": check_qwen25}[args.command](args.url)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
