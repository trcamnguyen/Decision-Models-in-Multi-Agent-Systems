"""Recompute published paired results locally with the Python standard library."""
import csv
import json
from collections import Counter
from math import comb, isclose
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "reports/tau2"


def table(name):
    with (DATA / f"{name}.csv").open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def check(condition, label):
    if not condition:
        raise ValueError(label)


def exact(wins, losses):
    n = wins + losses
    return min(1.0, 2 * sum(comb(n, i) for i in range(min(wins, losses) + 1)) / 2**n)


def main():
    scores = json.loads((ROOT / "manifests/tau2_global_single_dual_frozen_s42.json")
                        .read_text(encoding="utf-8"))["scores"]
    rows = table("pilot54")
    summary = json.loads((DATA / "summary.json").read_text(encoding="utf-8"))
    check(len(rows) == len(scores) == 54, "cohort size")
    check({r["id"]: int(r["single"]) for r in rows} == scores, "frozen scores")
    domains = ("airline", "retail", "telecom")
    check(Counter(r["domain"] for r in rows) == dict(zip(domains, (15, 15, 24))), "domains")
    print("arm    airline retail telecom   total   wins losses   exact_p")
    for arm, expected in zip(("single", "v1", "v2", "v3", "v31", "v32", "core"),
                             (40, 39, 34, 41, 43, 40, 37), strict=True):
        check(all(r[arm] in ("0", "1") for r in rows), arm)
        by_domain = [sum(int(r[arm]) for r in rows if r["domain"] == d) for d in domains]
        check(sum(by_domain) == expected, arm + " total")
        wins = sum(r[arm] > r["single"] for r in rows)
        losses = sum(r[arm] < r["single"] for r in rows)
        print(f"{arm:7}", *[f"{n:6}" for n in by_domain],
              f"{expected:7} {wins:6} {losses:6} {exact(wins, losses):10.5f}")
    for arm in ("single", "v31", "v32", "core"):
        totals = summary["totals"][arm]
        for key in ("tools", "agent_errors", "with_error", "worker_tokens", "service_tokens",
                    "api_usd", "max_steps", "reviews", "repairs", "drafts"):
            check(isclose(sum(float(r[arm + "_" + key]) for r in rows), totals[key]), arm + key)
        clean = sum(r[arm] == "1" and r[arm + "_with_error"] == "0" for r in rows)
        print(arm, "clean passes", clean, "errors/tools", totals["agent_errors"], "/", totals["tools"],
              "service tokens", totals["service_tokens"], "API USD", round(totals["api_usd"], 5))
    wins = sum(r["single_with_error"] > r["core_with_error"] for r in rows)
    losses = sum(r["single_with_error"] < r["core_with_error"] for r in rows)
    check((wins, losses) == (14, 3), "error-free tasks")
    print("Error-free task gains/losses", wins, losses, "exact_p", exact(wins, losses))
    drafts = table("drafts")
    check(len(drafts) == 252 and all(r["id"] in scores for r in drafts), "drafts")
    for key, field in (("screen", "gates"), ("verdict", "verdicts"), ("outcome", "outcomes")):
        check(Counter(r[key] for r in drafts if r[key]) == summary[field], field)
    repair = [r for r in drafts if r["outcome"] == "returned"]
    first = [r for r in repair if r["first_repair"] == "1"]
    after = [r for r in drafts if r["outcome"] == "withdrawn" and r["same_actor"]]
    check(all(r["feedback_received"] == "1" for r in repair), "feedback on repair")
    check(Counter(r["next_action"] for r in repair) == {"identical": 126, "read": 1, "ask": 12},
          "response to review")
    check(len(first) == 18 and sum(r["next_action"] == "identical" for r in first) == 11, "first")
    check(len(after) == 59 and all((r["same_actor"], r["same_history"], r["feedback_received"],
          r["next_action"]) == ("1", "1", "0", "identical") for r in after), "after withdrawal")
    print("Repair actions", dict(Counter(r["next_action"] for r in repair)),
          "tokens", sum(int(r["repair_tokens"]) for r in repair), "after withdrawal", len(after))
    probe = table("probe55")
    check(len(probe) == 55 and sum(r["screen"] == "ESCALATE" for r in probe) == 15, "probe")
    for name, group, value in (("single_modes", "mode", "passed"),
                               ("telecom_backbones", "model", "pass")):
        data = table(name)
        for group_id in sorted({r[group] for r in data}):
            subset = [int(r[value]) for r in data if r[group] == group_id]
            print(group_id, sum(subset), "/", len(subset))
    official = table("telecom_official50")
    check(len({r["id"] for r in official}) == len(official) == 50, "official50")
    check([sum(float(r[a]) for r in official) for a in ("single", "jev")] == [50, 46], "Telecom")
    print("OK")


if __name__ == "__main__":
    main()
