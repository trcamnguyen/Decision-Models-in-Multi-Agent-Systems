from collections import Counter
from statistics import mean


def resources(rows):
    events = [event for r in rows for event in r["events"]]
    totals = {}
    for kind, roles in (("generation", {"proposer", "binder", "verifier", "review"}),
                        ("review", {"review"}), ("decision", {"screen", "next_action"})):
        selected = [e for e in events if e["kind"] in roles]
        totals[kind + "_calls"] = len(selected)
        for field in ("input", "output", "usd"):
            values = [e[field] for e in selected]
            totals[kind + "_" + field] = None if None in values else sum(values)
    totals["seconds"] = sum(r["seconds"] for r in rows)
    return totals


def summarize(batch, records):
    rows = [records[p.key] for p in batch if p.key in records]
    expected = Counter(p.episode for p in batch)
    done = Counter(r["episode"] for r in rows)
    complete = [resources([r for r in rows if r["episode"] == ep])
                for ep in expected if expected[ep] == done[ep]]
    averages = {k: mean(x[k] for x in complete) if all(x[k] is not None for x in complete) else None
                for k in complete[0]} if complete else {}
    by_level = {}
    for level in sorted({p.level for p in batch}):
        subset = [r for r in rows if r["level"] == level]
        pending = sum(r["score"]["correct"] is None for r in subset)
        by_level[level] = dict(expected=sum(p.level == level for p in batch), scored=len(subset)-pending,
                               pending_review=pending, correct=sum(r["score"]["correct"] is True for r in subset))
    correct = sum(r["score"]["correct"] is True for r in rows)
    review = [p.key for p in batch if p.key in records and records[p.key]["score"]["correct"] is None]
    scored = len(rows) - len(review)
    return dict(expected=len(batch), scored=scored, correct=correct, pending_review=review,
                missing=len(batch)-len(rows),
                possible_accuracy=[correct / len(batch), (correct + len(batch)-scored) / len(batch)],
                strict_accuracy=correct / len(batch) if scored == len(batch) else None,
                accuracy_scored=correct / scored if scored else None, by_level=by_level,
                reasons=Counter(r["score"]["reason"] for r in rows),
                termination=Counter(r["prediction"]["termination"] for r in rows),
                decisions=Counter(e["choice"] for r in rows for e in r["events"] if "choice" in e),
                verdicts=Counter(d["verdict"] for r in rows for d in r["prediction"]["drafts"] if "verdict" in d),
                complete_episodes=len(complete), mean_per_episode=averages, totals=resources(rows))
