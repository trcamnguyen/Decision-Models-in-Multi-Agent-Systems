"""Freeze diagnosed omissions, read-only controls and a separate validation set."""

import argparse
import json
import random
from pathlib import Path

from routerlab.toolsandbox.contracts import Artifact, EpisodeState
from routerlab.toolsandbox.reply_fill import reply_fill_evidence

from prepare_toolsandbox_policy_study import choose, family


ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "runs"
POLICY = RUNS / "freeze-ts-policy-20261215"
HANDOFF = RUNS / "freeze-ts-handoff-pilot30-20261215"
FORKS = RUNS / "freeze-ts-forks12-pplx-20261215"
V3 = RUNS / "freeze-ts-v3-full129-20261215"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def rows(path):
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


def payloads(trace, source):
    events = []
    for step in trace["trajectory"]:
        executor = step.get("executor")
        if not executor:
            continue
        events.extend(executor["tool_calls"])
        record = {
            "task_id": trace["task_id"], "source": str(source.relative_to(ROOT)),
            "step": step["step"], "artifact": executor["artifact"],
            "dialogue": step["router_state"]["user_dialogue"], "tool_events": list(events),
        }
        state = EpisodeState(record["task_id"], (), dialogue=record["dialogue"], tool_events=events)
        yield record, reply_fill_evidence(state, Artifact(**record["artifact"]))


def diagnostic(gold):
    sources = [
        POLICY / "runs/validation_handoff/policy-s42/public_trace.jsonl",
        HANDOFF / "variants/runs/pplx_handoff/pilot30-handoff-s42/public_trace.jsonl",
        POLICY / "runs/validation_progress/policy-s42/public_trace.jsonl",
        POLICY / "runs/validation_terminal/policy-s42/public_trace.jsonl",
        *sorted(path for path in V3.glob("runs/*/*/public_trace.jsonl") if "single" not in path.parts),
    ]
    gaps = {}
    for source in sources:
        for trace in rows(source):
            if trace.get("finalization", {}).get("response_emitted"):
                continue
            for record, evidence in payloads(trace, source):
                if evidence:
                    task = record["task_id"]
                    gaps.setdefault(task, {**record, "group": gold[task]["group"], "evidence": evidence})
                    break

    pilot_results = read(HANDOFF / "analysis/results.json")["pplx_handoff"]["tasks"]
    controls = []
    source = sources[1]
    for trace in rows(source):
        if not pilot_results[trace["task_id"]]["pass"] or not trace["finalization"]["response_emitted"]:
            continue
        delivered = trace["finalization"]["source_artifact_id"]
        for record, evidence in payloads(trace, source):
            if record["artifact"]["artifact_id"] == delivered:
                assert not evidence
                controls.append(record)
                break
    return list(gaps.values()), controls[:12]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    args = parser.parse_args()
    gold = read(RUNS / "freeze-ts-v2-20261215/analysis/gold.json")
    inventory = read(args.root / "manifests/toolsandbox_full129_s42.json")
    items = {item["task_id"]: item for item in inventory["episodes"]}
    gaps, controls = diagnostic(gold)
    used = set(read(HANDOFF / "freeze.json")["cohort"])
    plan = read(POLICY / "study_plan.json")
    used |= set(plan["development"]) | set(plan["validation"])
    used |= {item["task_id"] for item in read(FORKS / "manifests/holdout_sources.json")["episodes"]}
    used |= {item["task_id"] for item in gaps + controls}
    diagnosed = {family(item["task_id"]) for item in gaps}
    selected = {}
    rng = random.Random(451)
    for group, count in (("factual_answer", 12), ("state_change", 8), ("insufficient_information", 4)):
        eligible = [task for task, entry in gold.items() if entry["group"] == group and task not in used]
        new_family = [task for task in eligible if family(task) not in diagnosed]
        prefer = new_family if len(new_family) >= count else eligible
        selected.update(dict.fromkeys(choose(prefer, count, rng), group))
    write(args.root / "analysis/diagnostic_inputs.json", {"omissions": gaps, "controls": controls})
    write(args.root / "manifests/reply_validation_s42.json",
          {**inventory, "episodes": [items[task] for task in sorted(selected)]})
    write(args.root / "analysis/reply_study_plan.json", {
        "seed": 451, "scenario_seed": 42, "validation": selected,
        "development_exact_overlap": sorted(set(selected) & used),
        "diagnostic_family_overlap": sorted({family(task) for task in selected} & diagnosed),
        "mechanism_gate": "produce at least one correct missing factual reply and leave delivered controls unchanged",
        "validation_gate": "gain >=2 ETP while spend <=110%, or no ETP loss while spend <=90% of baseline",
        "validation_reference": "the same task rows from the frozen full_handoff run",
    })
    print(f"{len(gaps)} natural eligible omissions, {len(controls)} delivered controls, {len(selected)} frozen validation tasks.")


if __name__ == "__main__":
    main()
