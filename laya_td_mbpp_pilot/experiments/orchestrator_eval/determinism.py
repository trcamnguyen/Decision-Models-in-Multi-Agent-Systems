"""Stage 5 - decisions that change when the same input is sent again (spec Stage 5, determinism check).

Compares two logs on their common (task, rotation) with identical input_hash; both must use the same design.

  python determinism.py --split test                                      # test vs determinism (30 tasks)
  python determinism.py --split dev --a v2_dev --b v2_d1_nocost           # same inputs sent twice on dev

Writes results/<split>/determinism.json.
"""
from __future__ import annotations

import argparse
import json

import data


def steps(tag: str, router: str) -> dict[tuple, dict]:
    path = data.LOGS / tag / f"{router}.jsonl"
    if not path.exists():
        return {}
    eps = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    return {(e["task_id"], e["perm"]): e["steps"][0] for e in eps if e["repeat"] == 0}


def compare(a: dict, b: dict) -> dict:
    keys = [k for k in a if k in b]
    if any(a[k]["input_hash"] != b[k]["input_hash"] for k in keys):
        raise SystemExit("the two logs use different inputs for the same task")
    both = [k for k in keys if a[k]["probs"] and b[k]["probs"]]
    diff = [max(abs(a[k]["probs"][w] - b[k]["probs"][w]) for w in a[k]["probs"]) for k in both]
    return {"n": len(keys), "changed": [k[0] for k in keys if a[k]["choice"] != b[k]["choice"]],
            "n_probs": len(both), "max_abs_prob_diff": max(diff) if diff else None,
            "n_probs_identical": sum(d == 0 for d in diff)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=data.SPLITS, required=True)
    ap.add_argument("--a", default="test")
    ap.add_argument("--b", default="determinism")
    args = ap.parse_args()
    out = {"a": args.a, "b": args.b, "routers": {}}
    for r in (f"A{i}" for i in range(1, 9)):
        c = out["routers"][r] = compare(steps(args.a, r), steps(args.b, r))
        d = "-" if c["max_abs_prob_diff"] is None else f"{c['max_abs_prob_diff']:.4f}"
        print(f"{r}: {len(c['changed'])}/{c['n']} decisions changed; max |dp| {d}; identical probs {c['n_probs_identical']}/{c['n_probs']}")
    (data.RESULTS / args.split / "determinism.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
