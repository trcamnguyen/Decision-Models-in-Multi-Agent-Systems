from __future__ import annotations


def aggregate(rows: list[dict]) -> dict:
    if not rows:
        return {"episodes": 0}
    count = len(rows)

    # ``official_similarity`` was the RouterLab v1/v2 name. Keep it as a
    # read-only compatibility path so historical JSONL files can be summarized
    # with the original ToolSandbox metric name without rewriting raw results.
    def similarity(row: dict) -> float:
        if "similarity" in row:
            return float(row["similarity"])
        return float(row["official_similarity"])

    summary = {
        "episodes": count,
        "similarity": sum(similarity(x) for x in rows) / count,
        "milestone_similarity": sum(x["milestone_similarity"] for x in rows) / count,
        "minefield_similarity": sum(x["minefield_similarity"] for x in rows) / count,
        "turn_count": sum(x["turn_count"] for x in rows) / count,
    }
    durations = [row["solve_seconds"] for row in rows if "solve_seconds" in row]
    if durations:
        summary["timed_episodes"] = len(durations)
        summary["mean_solve_seconds"] = sum(durations) / len(durations)
    return summary
