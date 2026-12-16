"""S3 / Gate A: how much of the frozen router payload Laya can see (no API calls).

Uses the pinned Laya checkpoint's own tokenizer and the SDK's own ``build_head`` /
``build_sequence``, on the exact request the frozen ``TypedPolicy`` sends
(``{**router_state, "agent_profiles": CARDS}`` + the CONTRACT question), for every decision
in the jev114-129 traces. Also times real CPU predictions on a sample.

  python scripts/toolsandbox_supplement/measure_laya.py [--latency-sample 40]
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import time
from collections import Counter

import common
from common import old_rows
from routerlab.decision_models import _load_laya, _systemone_question
from routerlab.toolsandbox.config import load_config
from routerlab.toolsandbox.policies import _routing_contract

CONTRACT, CARDS = _routing_contract(load_config(common.SUPPLEMENT_CONFIGS / "laya.json"))

CHECKPOINT = "convaiinnovations/laya-typed-decisions"
REVISION = "989e28febe5886389496fe13a8036c62b2a20ae0"
MAX_LEN = 1024
OPTION_CAP = 48


def pct(values, q):
    values = sorted(values)
    return values[min(len(values) - 1, int(round(q * (len(values) - 1))))]


def dist(values):
    return {"n": len(values), "min": min(values), "median": statistics.median(values),
            "p90": pct(values, 0.9), "max": max(values), "mean": statistics.fmean(values)}


class Measurer:
    def __init__(self, agent):
        from laya.common import build_head, render_options
        self.agent, self.tok = agent, agent.tok
        self.head_max_len = agent.cfg.get("head_max_len", 192)
        self.q = {"t": "choice", "ins": CONTRACT.instructions, "crit": dict(CONTRACT.options)}
        head, markers, stats = build_head(self.tok, self.q, self.head_max_len)
        self.head_len = len(head)
        self.room = max(0, MAX_LEN - self.head_len - 1)
        full_ins = self.enc("choice question: " + CONTRACT.instructions)
        kept_ins = head[1:markers[0] - 1]
        options = []
        for i, (name, rendered) in enumerate(zip(dict(CONTRACT.options), render_options(self.q))):
            full = self.enc(" " + rendered)
            end = markers[i + 1] if i + 1 < len(markers) else len(head) - 1
            kept = head[markers[i] + 1:end]
            options.append({"option": name, "rendered_tokens": len(full), "kept_tokens": len(kept),
                            "cut": kept != full,
                            "kept_text": self.tok.decode(kept)})
        self.head = {
            "max_len": MAX_LEN, "head_max_len": self.head_max_len, "head_len": self.head_len,
            "state_room": self.room, "sdk_option_cap": OPTION_CAP,
            "tokens_per_option_after_head_budget": stats["tokens_per_option"],
            "options_distinct": stats["options_distinct"],
            "instruction_tokens": len(full_ins), "instruction_kept_tokens": len(kept_ins),
            "instruction_cut": kept_ins != full_ins,
            "instruction_kept_text": self.tok.decode(kept_ins),
            "options": options, "options_cut": sum(o["cut"] for o in options),
        }

    def enc(self, text: str) -> list[int]:
        return self.tok(text.replace(self.tok.mask_token, " "), add_special_tokens=False)["input_ids"]

    def spans(self, state: dict) -> tuple[int, dict]:
        """Token span [start, end) of every top-level key and of each agent card (prefix tokenization)."""
        text = json.dumps(state, ensure_ascii=False)
        total = len(self.enc(text))
        out = {}
        keys = list(state)
        for i, key in enumerate(keys):
            start = text.index(json.dumps(key, ensure_ascii=False) + ": ", 0 if i == 0 else out[keys[i - 1]]["_c1"])
            end = start + len(json.dumps(key, ensure_ascii=False) + ": " + json.dumps(state[key], ensure_ascii=False))
            out[key] = {"_c0": start, "_c1": end,
                        "start": len(self.enc(text[:start])), "end": len(self.enc(text[:end]))}
        for key in out:
            span = out[key]
            span["status"] = ("kept" if span["end"] <= self.room else
                              "dropped" if span["start"] >= self.room else "partial")
        cards = {}
        if "agent_profiles" in state:
            base = out["agent_profiles"]["_c0"]
            for name, card in state["agent_profiles"].items():
                piece = json.dumps(name, ensure_ascii=False) + ": " + json.dumps(card, ensure_ascii=False)
                c0 = text.index(piece, base)
                s, e = len(self.enc(text[:c0])), len(self.enc(text[:c0 + len(piece)]))
                cards[name] = "kept" if e <= self.room else "dropped" if s >= self.room else "partial"
        return total, {"keys": out, "cards": cards}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--latency-sample", type=int, default=40)
    args = parser.parse_args()
    t0 = time.perf_counter()
    agent = _load_laya(CHECKPOINT, device="cpu", revision=REVISION)
    load_seconds = time.perf_counter() - t0
    m = Measurer(agent)

    rows = old_rows("jev114")
    states = []
    for row in rows.values():
        for event in row["trajectory"]:
            states.append((row["task_id"], event["step"], event["decision"]["request"]["state"]))
    totals, dropped, truncated = [], [], 0
    key_status: dict[str, Counter] = {}
    cards_dropped_or_cut = Counter()
    lost_essential = Counter()
    variant_totals, variant_truncated = [], 0
    for task, step, state in states:
        total, spans = m.spans(state)
        totals.append(total)
        dropped.append(max(0, total - m.room))
        truncated += total > m.room
        for key, span in spans["keys"].items():
            key_status.setdefault(key, Counter())[span["status"]] += 1
        cards_dropped_or_cut[sum(v != "kept" for v in spans["cards"].values())] += 1
        for key in ("user_dialogue", "current_state", "coordination", "budget", "last_dispatch",
                    "allowed_actions", "available_capabilities_by_role", "initial_user_request"):
            if key in spans["keys"] and spans["keys"][key]["status"] != "kept":
                lost_essential[key] += 1
        variant = {k: v for k, v in state.items() if k != "agent_profiles"}
        vt = len(m.enc(json.dumps(variant, ensure_ascii=False)))
        variant_totals.append(vt)
        variant_truncated += vt > m.room

    rng = random.Random(42)
    sample = rng.sample(states, min(args.latency_sample, len(states)))
    question = _systemone_question(CONTRACT)
    for _ in range(2):                                  # warm-up, not recorded
        agent.predict(dict(sample[0][2]), question, max_len=MAX_LEN)
    latencies, usage_checks, choices = [], Counter(), Counter()
    for task, step, state in sample:
        start = time.perf_counter()
        result = agent.predict(dict(state), question, max_len=MAX_LEN)
        latencies.append(time.perf_counter() - start)
        usage = result.get("usage", {})
        total, _ = m.spans(state)
        usage_checks["state_tokens_equal"] += usage.get("state_tokens") == total
        usage_checks["truncated_flag_equal"] += bool(usage.get("truncated")) == (total > m.room)
        choices[(result.get("answers", {}).get(CONTRACT.name) or {}).get("choice")] += 1

    n = len(states)
    report = {
        "checkpoint": f"{CHECKPOINT}@{REVISION}",
        "sdk": __import__("importlib").metadata.version("laya"),
        "source": "jev114-129 decision.request.state (router_state + agent_profiles), all decisions",
        "states": n, "tasks": len(rows),
        "head": m.head,
        "state_tokens": dist(totals),
        "states_truncated": truncated, "states_truncated_rate": truncated / n,
        "tokens_dropped": dist(dropped),
        "truncation_side": "tail (state is a dict, SDK keeps the first `room` tokens)",
        "top_level_key_status": {k: dict(v) for k, v in key_status.items()},
        "states_losing_key": dict(lost_essential),
        "cards_in_state_not_fully_kept_histogram": {str(k): v for k, v in sorted(cards_dropped_or_cut.items())},
        "ablation_without_agent_profiles": {"state_tokens": dist(variant_totals),
                                            "states_truncated": variant_truncated,
                                            "states_truncated_rate": variant_truncated / n},
        "cpu_latency": {"load_seconds": load_seconds, "sample": len(sample), **dist(latencies),
                        "router_timeout_seconds": 45,
                        "note": "TypedPolicy sets adapter.model.timeout_seconds, but LayaAdapter does not "
                                "enforce it (local call); only the 600 s episode wall time applies."},
        "sdk_usage_cross_check": dict(usage_checks),
        "sample_choices": {str(k): v for k, v in choices.items()},
    }
    common.write_json(common.RESULTS / "laya_input_measure.json", report)
    print(json.dumps({k: v for k, v in report.items()}, indent=1, ensure_ascii=False)[:9000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
