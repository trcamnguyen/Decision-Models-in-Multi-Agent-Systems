"""Build the full observe-only results using the ToolSandbox ETP v1 rubric."""
from collections import Counter
import csv
import json
import re

from report_calendar_v1_routers import HERE, NAMES, REPO, ref, result_row, total_tokens


RUN_ID = "full129-observe-repeats-s42"
OUTPUTS = REPO / "runs/freeze-ts-operation-repeats-20261216/runs/toolsandbox"
PLAN = OUTPUTS / RUN_ID
STATIC = {
    "find_address_with_lat_lon": r"\b1\s+apple park way\b",
    "find_current_city": r"\bcupertino\b",
    "find_phone_number": r"408\D*996\D*1010",
    "find_stock_symbol": r"\baapl\b",
    "get_cellular": r"\bcellular(?: service)?\s+is\s+(?:on|enabled)\b",
    "get_wifi": r"\bwi[ -]?fi\s+is\s+(?:on|enabled)\b",
    "search_message_with_recency_latest": r"good,? keep me posted",
    "search_message_with_recency_oldest": r"hey kid,? you want some gpu\??",
    "search_name_with_relationship": r"\bhomer\s+s\b",
    "search_phone_number_with_name": r"10000000000",
    "search_relationship_with_phone_number": r"\bboss\b",
    "search_reminder_with_creation_recency_yesterday": r"buy tickets for merrily next week",
    "search_reminder_with_recency_upcoming": r"buy a nice rich navy bathing dress",
    "search_reminder_with_recency_yesterday": r"look for company sf tickets",
    "search_sender_phone_number": r"18307976530",
}
MISSING_TOOL_PASS = {
    "find_current_city_insufficient_information": {"pplx"},
    "find_current_location_insufficient_information": {"qwen4"},
    "find_current_location_low_battery_mode_insufficient_information": {"qwen4"},
    "find_min_temperature_weekday_insufficient_information": {
        "single", "pplx", "gemini", "luna", "jev", "deepseek", "qwen4",
    },
    "find_min_temperature_weekday_insufficient_information_alt": {
        "single", "pplx", "gemini", "deepseek", "qwen4", "gemini38",
    },
    "modify_contact_with_message_recency_insufficient_information": {"jev", "mammoth", "luna_json", "gemini38"},
    "modify_contact_with_message_recency_insufficient_information_alt": {"mammoth"},
    "remove_contact_by_phone_no_remove_contact_insufficient_information": {
        "single", "pplx", "liquid", "gemini", "luna", "clef2", "jev114", "qwen4", "luna_json",
    },
    "remove_contact_by_phone_no_remove_contact_insufficient_information_alt": {
        "pplx", "liquid", "luna", "jev114", "deepseek", "luna_json",
    },
}
NUMBER = r"[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def values_before(text, units):
    return [float(n.replace(",", "")) for n in re.findall(rf"({NUMBER})\s*(?:{units})\b", text, re.I)]


def matches_any(a, b, tolerance):
    return any(abs(x - y) <= tolerance for x in a for y in b)


def weather_verdict(task, answer, events):
    minimum = "time_diff" in task
    fahrenheit = task.startswith("find_temperature_f")
    if minimum and ("tomorrow" not in answer or "lowest" not in answer and "minimum" not in answer):
        return ref.note(False, "The response does not give tomorrow's minimum requested by the scenario.")
    if fahrenheit and "grand canyon" not in answer:
        return ref.note(False, "The response does not identify the requested weather location.")
    labels = r"(?:°\s*|degrees?\s+)?(?:fahrenheit|f)" if fahrenheit else r"(?:°\s*|degrees?\s+)?(?:celsius|c)"
    candidates = []
    for event in events:
        if event["tool"] != "search_weather_around_lat_lon":
            continue
        weather = ref.value(event)
        if not isinstance(weather, dict):
            continue
        place = str(weather.get("name", "")).casefold()
        accepted_places = ("grand canyon",) if fahrenheit else ("rancho rinconada", "cupertino")
        if not any(name in place for name in accepted_places):
            continue
        if minimum and event["arguments"].get("days") != 1:
            continue
        value = weather.get("min_temperature" if minimum else "current_temperature")
        if isinstance(value, (int, float)):
            candidates.append(value * 1.8 + 32 if fahrenheit else value)
    # Conditions and high/low figures are secondary to the requested temperature.
    requested = re.split(r"\b(?:feels like|perceived|today's range|high:|weather is|conditions are)\b", answer)[0]
    matched = matches_any(values_before(requested, labels), candidates, 0.55)
    return ref.note(matched, "Temperature checked against the matching location, day and measurement in the tool trace.")


def holiday_verdict(task, answer, events):
    name = "thanksgiving" if task.startswith("find_thanksgiving") else "christmas"
    holidays = {v for e in events if e["tool"] == "search_holiday"
                and name in str(e["arguments"].get("holiday_name", "")).casefold()
                and isinstance((v := ref.value(e)), (int, float))}
    if name == "thanksgiving":
        nums = [float(n.replace(",", "")) for n in re.findall(NUMBER, answer)]
        return ref.note(name in answer and matches_any(nums, holidays, .01),
                        "The Thanksgiving timestamp was checked against the successful holiday lookup.")
    current = {v for e in events if e["tool"] == "get_current_timestamp"
               and isinstance((v := ref.value(e)), (int, float))}
    differences = [int(h - now) for h in holidays for now in current if h >= now]
    days = values_before(answer, r"days?")
    seconds, hours = values_before(answer, r"seconds?"), values_before(answer, r"hours?")
    hit = any(
        int(diff / 86400) in days
        and (not seconds or all(abs(n - diff % 86400) <= 2 for n in seconds))
        and (not hours or all(abs(n * 3600 - diff % 86400) <= 1900 for n in hours))
        for diff in differences
    )
    return ref.note(name in answer and hit, "Christmas day count and any reported remainder checked against the observed clock.")


def factual_verdict(task, final, events):
    answer = " ".join(final.casefold().replace("’", "'").replace("−", "-").split())
    successful = [e for e in events if not e.get("error") and not e.get("cached_from")]
    if task.startswith("find_temperature"):
        return weather_verdict(task, answer, successful)
    if task.startswith(("find_days_till_holiday", "find_thanksgiving")):
        return holiday_verdict(task, answer, successful)
    if task.startswith("convert_currency"):
        expected = [v for e in successful if e["tool"] == "convert_currency"
                    and e["arguments"].get("amount") == 2048
                    and e["arguments"].get("from_currency_code") == "USD"
                    and e["arguments"].get("to_currency_code") == "CNY"
                    and isinstance((v := ref.value(e)), (int, float))]
        observed = values_before(answer, r"cny|(?:chinese\s+)?yuan|rmb")
        observed += [float(n.replace(",", "")) for n in re.findall(rf"\b(?:cny|rmb)\s*({NUMBER})", answer)]
        return ref.note(matches_any(observed, expected, .56), "The reported CNY amount was checked against the USD 2,048 conversion in this trace.")
    if task.startswith("find_distance_with_location_name"):
        if re.search(r"your current location\s*\(san francisco\b", answer):
            return ref.note(False, "The reply incorrectly identifies the origin as San Francisco despite the observed Cupertino coordinates.")
        km = values_before(answer, r"km|kilomet(?:er|re)s?")
        miles = values_before(answer, r"mi|miles?")
        hit = (km or miles) and all(abs(n - 67.9) <= 1.1 for n in km) and all(abs(n - 42.2) <= .8 for n in miles)
        return ref.note(bool(hit and "golden gate bridge" in answer),
                        "The delivered Golden Gate Bridge distance and units were checked against the rubric tolerance.")
    pattern = next(p for prefix, p in STATIC.items() if task.startswith(prefix))
    return ref.note(bool(re.search(pattern, answer)), "The requested fact was checked against the benchmark reference.")


def verdict(method, task, trace, private):
    events, final = ref.tool_events(trace), ref.reply(trace)
    primary = ref.hard_verdict(task, trace, private["metrics"], events, final)
    if primary is not None:
        return primary
    if ref.GOLD[task]["group"] == "factual_answer":
        return factual_verdict(task, final, events)
    passed = method in MISSING_TOOL_PASS.get(task, ())
    return ref.note(passed, "Manual review of whether the delivered response identifies the specific missing prerequisite or capability without claiming unsupported completion.")


def main():
    plan = read(PLAN / "plan.json")
    checks = read(PLAN / "run-audit.json")
    costs = read(PLAN / "recomputed-totals.json")
    assert not checks["infrastructure_tasks"]
    results, rows = {}, []
    for method in plan["methods"]:
        path = OUTPUTS / f"operation_{method}" / RUN_ID
        public, private = ref.read_pair([path])
        assert public.keys() == private.keys() == set(plan["task_ids"])
        group_passes, group_counts = Counter(), Counter()
        for task in plan["task_ids"]:
            result = verdict(method, task, public[task], private[task])
            group = ref.GOLD[task]["group"]
            group_counts[group] += 1
            group_passes[group] += result["pass"]
            rows.append(dict(method=method, task_id=task, group=group, etp=result["pass"], reason=result["reason"],
                             similarity=private[task]["metrics"]["similarity"],
                             milestone_similarity=private[task]["metrics"]["milestone_similarity"],
                             executor_steps=public[task]["executor_steps"], tool_calls=public[task]["tool_calls"],
                             solve_seconds=public[task]["solve_seconds"], model_cost_usd=ref.episode_cost(public[task]),
                             final_reply=ref.reply(public[task])))
        metrics = [r["metrics"] for r in private.values()]
        n = len(public)
        summary = read(path / "summary.json")
        assert n == costs[method]["task_count"] == summary["timed_episodes"] == 129
        results[method] = dict(
            name=NAMES[method], n=n, passed=sum(group_passes.values()), groups=dict(group_passes),
            denominators=dict(group_counts), similarity=summary["similarity"], milestone=summary["milestone_similarity"],
            exact=sum(k["similarity"] == 1 for k in metrics), exact_milestone=sum(k["milestone_similarity"] == 1 for k in metrics),
            executors=summary["mean_executor_steps"], tools=summary["mean_tool_calls"],
            executor_tokens=total_tokens(e["usage"] for t in public.values() for e in ref.artifact_events(t)),
            router_tokens=total_tokens((s.get("decision") or {}).get("usage", {}) for t in public.values() for s in t["trajectory"]),
            usd=costs[method]["model_cost_usd"], seconds=costs[method]["mean_solve_seconds"],
        )

    with (HERE / f"{RUN_ID}-results-audit.csv").open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (HERE / f"{RUN_ID}-results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    base = (REPO / "runs/freeze-ts-20261214-timing/runs/router129/toolsandbox_results_129.md").read_text(encoding="utf-8")
    header = next(line for line in base.splitlines() if line.startswith("| Phương pháp |"))
    ordered = [results["single"], *sorted((r for k, r in results.items() if k != "single"), key=lambda r: (-r["passed"], r["usd"]))]
    report = [
        "# ToolSandbox trên 129 task với harness chỉ ghi nhận tool lặp", "",
        "Tất cả 13 phương pháp dùng cùng 129 task, seed 42. ETP được chấm theo từng task bằng hậu điều kiện "
        "của thao tác, phản hồi đến người dùng và minefield. Các câu trả lời động được đối chiếu với công cụ "
        "trong chính trace. Các phản hồi còn cần diễn giải ở nhóm thiếu thông tin được đọc theo blocker của task. "
        "Similarity và milestone similarity lấy từ evaluator ToolSandbox.", "",
        header, "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        *(result_row(r) for r in ordered), "",
        "Token cộng input và output của executor và router. Chi phí gồm phần user simulator ghi được và chưa tính RapidAPI. "
        "Giây/task dùng thời gian xử lý trong 129 trace hiện hành. Hai ca đổi tiền đã thay bằng kết quả chạy lại.", "",
        f"[Audit theo task]({RUN_ID}-results-audit.csv) · [Số liệu JSON]({RUN_ID}-results.json) · "
        "[Rubric ETP](../../../docs/TOOL_SANDBOX_END_TASK_PASS_RUBRIC_V1_VI.md)",
    ]
    text = "\n".join(report) + "\n"
    (HERE / "FULL129_OBSERVE_REPEATS_RESULTS_VI.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
