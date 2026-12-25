"""Replay the optional reply-only call on archived omissions without executing tools."""

import argparse
import json
import time
from pathlib import Path

from routerlab.cli import _load_environment
from routerlab.database.clients import ChatClient
from routerlab.toolsandbox.config import load_config
from routerlab.toolsandbox.contracts import Artifact, EpisodeState
from routerlab.toolsandbox.reply_fill import fill_read_reply


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", required=True, type=Path)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    _load_environment()
    data = json.loads(args.inputs.read_text(encoding="utf-8"))
    config = load_config(args.config)
    results = json.loads(args.output.read_text(encoding="utf-8")) if args.output.exists() else {}

    class NoCall:
        def call(self, *_args, **_kwargs):
            raise AssertionError("An already delivered reply should not trigger any model call")

    for kind in ("omissions", "controls"):
        for record in data[kind]:
            key = f'{kind}/{record["task_id"]}'
            if key in results:
                continue
            artifact = Artifact(**record["artifact"])
            state = EpisodeState(
                record["task_id"], (), dialogue=record["dialogue"], tool_events=record["tool_events"],
            )
            settings = config["models"][config["expert_pool"][artifact.producer]]
            client = NoCall() if kind == "controls" else ChatClient(settings, config["requests"])
            revised, telemetry = fill_read_reply(
                state, artifact, client, deadline=time.monotonic() + 80,
                timeout=config["requests"]["executor_timeout_seconds"],
                provider=settings.get("extra_body", {}).get("provider"),
            )
            if kind == "controls":
                assert revised == artifact and telemetry is None
            results[key] = {
                "task_id": record["task_id"], "source": record["source"],
                "step": record["step"], "before": artifact.message_to_user,
                "after": revised.message_to_user, "telemetry": telemetry,
            }
            temp = args.output.with_suffix(".tmp")
            temp.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
            temp.replace(args.output)
            print(key, telemetry["outcome"] if telemetry else "unchanged", flush=True)


if __name__ == "__main__":
    main()
