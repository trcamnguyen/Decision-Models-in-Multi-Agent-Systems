"""Audit historical evidence and generate the LiteMAS planning tables offline.
Run from routerlab with PYTHONPATH=src;scripts. Requires local trace archives.
"""
import csv
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
from statistics import mean
from unittest.mock import patch

from check_litemas_replay import Replay
from routerlab.apibank import episode
from routerlab.litemas import apibank

A = Path("runs/apibank")
T = Path("runs/toolsandbox")
D = T / "official-maps-data3-s42-final"
N = T / "native-systems/paired-s42"
G = Path("runs/tau2_global/global200-l4-s42")
OUT = Path("reports/litemas_v1")


def read(path):
    return json.loads(Path(path).read_bytes())


def csv_rows(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def index(rows, field, ids=None):
    rows = list(rows)
    mapped = {r[field]: r for r in rows}
    assert len(mapped) == len(rows), field
    if ids is not None:
        assert mapped.keys() == set(ids), (field, mapped.keys() ^ set(ids))
    return mapped


def close(a, b, tol=0.000001):
    assert abs(float(a) - float(b)) < tol, (a, b)


SPEC = read("configs/litemas/v1.json")["benchmarks"]
J, NV, DS, GM = "Jev 1.14", "Nemotron", "DeepSeek", "Gemini Decisions"
MODELS = {J: "typesafe/jev-1.14", NV: "nvidia/nemotron-3.5-decision-8b",
          DS: "deepseek/deepseek-v4.1-flash-1214", GM: "google/gemini-decision-1-20261111"}
RO, LM, PG = "routing_only", "litemas", "litemas_progress"
SI, FX, RA, MO, SO = "Single", "Fixed", "Random", "Magentic-One", "SkillOrchestra"
CHECKS = {}
HISTORY = {}
PAIRS = []


def record(b, method, router, split, observations, status, source):
    total = len(observations)
    passed = sum(x[0] for x in observations.values())
    cost = sum(x[1] for x in observations.values())
    assert all(x[0] in (0, 1) and x[1] >= 0 for x in observations.values())
    key = (b, method, router, split)
    assert key not in HISTORY
    HISTORY[key] = dict(n=total, passed=passed, pct=round(100*passed/total, 2),
                        observed_usd=round(cost, 8), status=status, source=source)
    # Each split is a separate view. Never pool overlapping splits.
    for uid, (score, usd) in sorted(observations.items()):
        PAIRS.append(dict(benchmark=b, method=method, router=router, split=split,
                          task=uid, score=score, usd=round(usd, 10), status=status))


class RecordedTools:
    """Only return the observation recorded for that exact action."""
    def __init__(self, trace):
        self.steps = iter(trace["steps"])
        self.events = trace["events"]
        self.answer = None

    def view(self):
        self.step = next(self.steps)
        return self.events[self.step["event_range"][0]]["state"]["task"]

    def act(self, call):
        assert call == self.step["prediction"]["call"]
        obs = self.step["action"]
        if obs.get("name") == "Finish":
            self.answer = obs.get("answer")
        return obs


def api_bank():
    ids = read(SPEC["apibank"]["cohort"])
    assert len(ids) == 242
    rows = csv_rows("reports/apibank/episodes.csv")
    summary = index((r for r in csv_rows("reports/apibank/summary.csv")
                     if r["stratum"] == "all"), "mode")
    runs = ["etp_s42_b30_jev114_restored", "etp_s42_b30_jev114", "etp_s42_v1"]
    stats = {}
    for k, method in [("single30", SI), ("single10", "Single 10"), ("fixed", FX),
                      ("route_only", RO), ("jev", LM)]:
        subset = index((r for r in rows if r["mode"] == k), "episode", ids)
        obs, counts, models = {}, Counter(), Counter()
        for uid, row in subset.items():
            paths = ([A/"etp_s42_single30_242"/"single"] if k == "single30" else
                     [A/d/("single" if k == "single10" else k) for d in runs])
            raw = next((d/(uid+".json")).read_bytes() for d in paths if (d/(uid+".json")).exists())
            assert sha256(raw).hexdigest() == row["trace_sha256"], (k, uid)
            t = json.loads(raw)
            assert t["episode"] == uid and row["reason"] and t["stop"] == row["stop"]
            assert len(t["steps"]) <= (30 if k == "single30" else 10)
            close(sum(e["usd"] for e in t["events"]), row["usd"])
            for e in t["events"]:
                models[e["model"]] += 1
                decision = e["kind"] in ("screen", "next_action")
                if decision:
                    assert e["model"] == "typesafe/jev-1.14-20261014"
                    counts["decision_in"] += e["input"]
                    counts["decision_usd"] += e["usd"]
                else:
                    counts["generation_usd"] += e["usd"]
            if method in (RO, LM):
                client = Replay(t["events"], counts)
                with patch.object(episode, "Environment", return_value=RecordedTools(t)):
                    result = apibank.run_episode(t["initial"], row["level"], client, method)
                assert len(client.events) == len(t["events"])
                assert all(result[f] == t[f] for f in ("steps", "answer", "stop")), uid
                counts["replayed"] += 1
            obs[uid] = (int(row["etp"]), float(row["usd"]))
        assert sum(x[0] for x in obs.values()) == int(summary[k]["etp"])
        close(sum(x[1] for x in obs.values()), summary[k]["usd"], 0.00001)
        record("apibank", method, J if method in (RO, LM) else "", "242", obs,
               "reference" if k == "single10" else "inherited", "episodes.csv / "+k)
        expected = {"qwen/qwen3.5-9b"}
        if method in (RO, LM):
            expected.add("typesafe/jev-1.14-20261014")
        if method == LM:
            expected.add(MODELS[DS])
        assert set(models) == expected
        stats[method] = dict(counts, models=models, trace_hashes=len(obs))
    CHECKS["apibank"] = stats
    return stats


def traces(path):
    with (path / "public_trace.jsonl").open(encoding="utf-8-sig") as f:
        return index((json.loads(line) for line in f), "task_id")


def toolsandbox():
    from routerlab.litemas.toolsandbox import official_config
    from routerlab.toolsandbox.config import DEFAULTS, load_config

    ids = index(read(SPEC["toolsandbox"]["cohort"])["episodes"], "task_id")
    train, val, test = [index(read(N/f"manifests/{k}.json")["episodes"], "task_id")
                        for k in ("train", "validation", "test")]
    assert (len(train), len(val), len(test)) == (43, 13, 73)
    assert train.keys() | val.keys() | test.keys() == ids.keys() and len(ids) == 129
    rows = csv_rows(D/"audit-with-baselines.csv")
    full = read(D/"results-with-baselines.json")["reported_split"]
    common = read(D/"comparison-73.json")
    stats = {}
    for k, label, method, router in [
            ("single_cap7", "Single agent cap 7", SI, ""),
            ("jev114", J, RO, J), ("nemotron", NV, RO, NV),
            ("gemini", "Gemini Decision 1", RO, GM), ("deepseek", DS, RO, "DeepSeek 1017"),
            ("magentic", MO, MO, ""), ("skill-test", SO, SO, "")]:
        sub = index((r for r in rows if r["method"] == k), "task_id", test if method == SO else ids)
        obs, sums, models, workers = {}, Counter(), Counter(), Counter()
        if method in (MO, SO):
            original = traces(N/next(iter(sub.values()))["source"])
        else:
            folder = T/"official-nemotron-35-decision-8b-paid-s42/nemotron" if router == NV else D/k
            original = {} if router == NV else traces(Path(read(D/"plan.json")["methods"][k]))
            c = read(folder/"configuration.json")
            expected = (load_config("configs/toolsandbox/official_single_cap7.yaml") if method == SI
                        else official_config(c["router_model"], kind=c["workflow"]["router"]))
            for f in ("budget", "models", "workflow", "expert_pool", "user_simulator_model", "output_caps"):
                value = c[f]
                if f == "output_caps":
                    value = {**DEFAULTS[f], **value}
                    if k == "deepseek":
                        assert value["router"] == 4096 and expected[f]["router"] == 256
                        continue
                assert value == expected[f], (k, f)
        for uid, row in sub.items():
            if method in (MO, SO) or row["source"] == "official_original":
                t = original[uid]
            else:
                t = read(folder/"maps_only"/(uid+".json"))["trace"]
            assert t["task_id"] == uid and row["etp"] in ("True", "False") and row["reason"]
            simulator = sum(s["executor"]["usage"].get("user_simulator_cost_usd", 0)
                            for s in t["trajectory"] if "executor" in s)
            close(t["usage"]["cost_usd"] + simulator, row["cost_usd"])
            assert int(row["executor_steps"]) == t["executor_steps"]
            assert int(row["tool_calls"]) == t["tool_calls"]
            obs[uid] = (int(row["etp"] == "True"), float(row["cost_usd"]))
            sums["total"] += obs[uid][1]
            sums["dispatch"] += t["executor_steps"]
            sums["tools"] += t["tool_calls"]
            if method in (MO, SO):
                sums["orchestrator"] += t["usage_by_component"]["orchestrator"]["cost_usd"]
                continue
            sums["episode_retries"] += t["attempt_count"] - 1
            for step in t["trajectory"]:
                worker = step.get("executor") or {}
                if worker:
                    workers[worker.get("resolved_model", "unknown")] += 1
                    sums["worker_input"] += (worker.get("usage") or {}).get("input_tokens", 0)
                d = step.get("decision") or {}
                if method == RO and d:
                    name = d.get("resolved_model") or (d.get("raw") or {}).get("model") or "unknown"
                    if k != "deepseek":
                        assert d["valid"] and t["attempt_count"] == 1
                        assert not any((d.get("metadata") or {}).get(f) for f in
                                       ("refusal", "input_truncated", "state_tokens_dropped"))
                        assert '"task_id"' not in str(worker.get("request_messages"))
                    models[name] += 1
                    sums["decision_in"] += d["usage"]["input_tokens"]
                    sums["decision_usd"] += d["usage"]["cost_usd"]
        passed = sum(x[0] for x in obs.values())
        assert (len(obs), passed) == (full[k]["episodes"], full[k]["etp"])
        paired = {uid: obs[uid] for uid in test}
        if router != NV:  # Nemotron was added after comparison-73.json.
            assert sum(x[0] for x in paired.values()) == common[label]["etp"]
            close(sum(x[1] for x in paired.values()), common[label]["cost_usd"])
        if method in (SI, RO):
            assert set(workers) == {"qwen/qwen3.5-9b"}
        if method == RO:
            expected_model = {"jev114": "typesafe/jev-1.14-20261014",
                              "nemotron": "nvidia/nemotron-3.5-decision-8b-20261208",
                              "deepseek": "deepseek/deepseek-v4.1-flash-1017",
                              "gemini": MODELS[GM]}[k]
            assert set(models) == {expected_model}
        status = "reference" if k == "deepseek" else "inherited"
        for split, data in ([("129", obs)] if method != SO else []) + [("73", paired)]:
            record("toolsandbox", method, router, split, data, status, "Maps Data3 / "+k)
        stats[k] = dict(sums, models=models, workers=workers, sources=Counter(r["source"] for r in sub.values()))
    labels = read(N/"official-baseline-metrics-audit.json")["skill-val"]
    validation = traces(N/"skillorchestra-validation-maps-data3")
    assert validation.keys() == labels.keys() == val.keys()
    val_obs = {u: (int(labels[u]["etp"]), validation[u]["usage"]["cost_usd"]) for u in val}
    for split, data in [("13", val_obs), ("86", {**val_obs, **paired})]:
        record("toolsandbox", SO, "", split, data, "reference", "Skill validation / Maps Data3")
    learn = index(read(N/"skill-train/traces.json"), "query_id", train)
    stats["training_rollouts_usd"] = sum(t["total_cost_usd"] for q in learn.values() for t in q["trajectories"])
    CHECKS["toolsandbox"] = stats
    return stats


def tau2():
    p = read(G/"protocol.json")
    assert p["paired"]["seed"] == 42 and p["paired"]["worker"] == "Qwen/Qwen3.5-2B"
    assert p["mas"]["revision_mode"] == "prerequisite"
    assert p["mas"]["budget"] == dict(max_steps=150, max_errors=10, timeout=900, internal_step_cost=1)
    for path, signature in p["mas"]["sources"].items():
        assert sha256(Path(path).read_bytes()).hexdigest() == signature, path
    ids = index(read(SPEC["tau2"]["cohort"])["episodes"], "episode_id")
    assert len(ids) == 200
    matched = index(csv_rows("docs/TAU2_GLOBAL200_MATCHED.csv"), "id", ids)
    summary = read("docs/TAU2_GLOBAL200_SUMMARY.json")["all"]
    counts, models = Counter(), Counter()
    for k in ("single", "prerequisite"):
        obs = {}
        for uid, row in matched.items():
            folder = G/k/"dual"/uid
            result = read(folder/"result.json")
            assert result["id"] == uid and ids[uid]["domain"] == result["domain"] == row["domain"]
            assert result["reward"] == int(row[k+"_score"]) and result["reward_info"] is not None
            assert result["worker"]["models"] == ([p["paired"]["worker"]] if result["worker"]["calls"] else [])
            counts[k+"_no_worker"] += int(not result["worker"]["calls"])
            obs[uid] = (int(result["reward"]), float(row[k+"_api_usd"]))
            if k == "prerequisite":
                for r in read(folder/"trajectory.json")["routes"]:
                    for stage, data in [("routing", r), ("screens", r.get("screen"))]:
                        if stage == "routing" and "repair_of" in r:
                            assert "metadata" not in r
                            counts["same_author_repairs"] += 1
                            continue
                        if data:
                            models[data["metadata"]["resolved_model"]] += 1
                            counts[stage] += 1
                            counts[stage+"_input"] += data["usage"]["input_tokens"]
        assert sum(x[0] for x in obs.values()) == summary[k]["score"]
        close(sum(x[1] for x in obs.values()), summary[k]["api_usd"])
        single = k == "single"
        record("tau2", SI if single else LM, "" if single else "Jev 1.13", "200", obs,
               "inherited" if single else "reference", "Global200 L4 / "+k)
    for stage in ("routing", "screens"):
        assert counts[stage] == summary["prerequisite"][stage]
    assert set(models) == {"typesafe/jev-1.13-20260917"}
    CHECKS["tau2"] = dict(counts, models=models, results=400, source_hashes=len(p["mas"]["sources"]))
    return summary, counts


NAMES = {"apibank": "API-Bank", "toolsandbox": "ToolSandbox", "tau2": "τ²-Bench"}
SIZES = dict(apibank=242, toolsandbox=129, tau2=200)
ARMS = [(m, "") for m in (SI, FX, RA, MO, SO)] + [
    (m, r) for m in (RO, LM, PG) for r in MODELS]


def plan(api, ts, tau):
    totals, calls = tau
    dual = totals["prerequisite"]
    proxy = {J: ts["jev114"], NV: ts["nemotron"], DS: ts["deepseek"], GM: ts["gemini"]}
    rates = {r: x["decision_usd"]/x["decision_in"] for r, x in proxy.items()}
    dev = {r["method"]: float(r["estimated_all_paid_usd"]) for r in
           csv_rows("reports/apibank/nemotron_train100/summary.csv") if r["level"] == "all"}
    progress = dev["jev_progress"]/dev["jev"]
    CHECKS["assumptions"] = dict(usd_per_million_input_equivalent={k: v*1e6 for k, v in rates.items()},
                                progress_multiplier=progress, gpu_per_200=1.35, seed=42, trials=1)
    rows = []
    for b, n in SIZES.items():
        for method, router in ARMS:
            size = 73 if b == "toolsandbox" and method == SO else n
            old = HISTORY.get((b, method, router, str(size)))
            if old:
                assert old["status"] == "inherited" and old["n"] == size
                usd = old["observed_usd"]
                basis = "observed"
            elif method in (MO, SO):
                orch = ts["magentic" if method == MO else "skill-test"]["orchestrator"]
                base = api[RO]["generation_usd"] if b == "apibank" else totals["single"]["api_usd"]
                usd = base + orch * size / (129 if method == MO else 73)
                basis = "native_transfer"
            elif method in (RA, FX):
                base = (api[RO]["generation_usd"] if b == "apibank" else
                        mean(x["total"]-x["decision_usd"] for x in proxy.values()) if b == "toolsandbox"
                        else totals["single"]["api_usd"])
                usd = base * 1.25
                basis = "worker_proxy"
            else:
                rate = rates[router]
                screen = method != RO
                if b == "apibank":
                    x = api[LM if screen else RO]
                    usd = x["generation_usd"] + x["decision_in"]*rate
                elif b == "toolsandbox":
                    x = proxy[router]
                    usd = x["total"]
                    if screen:
                        tokens = x["worker_input"] * 1.2
                        usd += tokens * (rate + 0.2*rates[DS]) + 0.1*(x["total"]-x["decision_usd"])
                else:
                    usd = dual["caller_usd"] + dual["judge_usd"] + calls["routing_input"]*rate
                    if screen:
                        usd += dual["review_usd"] + calls["screens_input"]*rate
                if method == PG:
                    usd *= progress
                basis = "trace_proxy" if method != PG else "progress_proxy"
            gpu = 1.35 if b == "tau2" else 0
            rows.append(dict(benchmark=b, method=method, router=router, planned_checkpoint=MODELS.get(router,""),
                             n=size, metric=SPEC[b]["metric"], status="inherited" if old else "pending",
                             passed=old["passed"] if old else "", pct=old["pct"] if old else "",
                             observed_api_usd=old["observed_usd"] if old else "",
                             remaining_n=0 if old else size, remaining_api_usd=0 if old else round(usd, 6),
                             remaining_gpu_usd=0 if old else gpu, full_api_usd=round(usd, 6),
                             full_gpu_usd=gpu, basis=basis, source=old["source"] if old else ""))
    assert len(rows) == 51 and sum(r["n"] for r in rows) == 9651
    return rows


def save(name, rows):
    with (OUT/name).open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def budgets(rows):
    output = []
    for b in [*SIZES, "total"]:
        group = [r for r in rows if b in (r["benchmark"], "total")]
        def amount(key):
            return sum(r[key] for r in group)
        remaining = amount("remaining_api_usd") + amount("remaining_gpu_usd")
        output.append(dict(benchmark=b, inherited=sum(r["status"]=="inherited" for r in group),
                           cells=len(group), tasks=amount("n"), pending=amount("remaining_n"),
                           api=round(amount("remaining_api_usd"), 6), gpu=round(amount("remaining_gpu_usd"), 6),
                           total=round(remaining, 6), buffer30=round(1.30*remaining, 6),
                           decision_arms=round(sum(r["remaining_api_usd"] + r["remaining_gpu_usd"]
                                                   for r in group if r["router"]), 6),
                           decision_fresh=round(sum(r["full_api_usd"] + r["full_gpu_usd"]
                                                    for r in group if r["router"]), 6),
                           fresh=round(amount("full_api_usd")+amount("full_gpu_usd"), 6)))
    return output


def report(rows, budget):
    def score(b, method, router, split):
        x = HISTORY.get((b, method, router, split))
        if not x or x["status"] != "inherited":
            return "—"
        return f"{x['passed']}/{x['n']} ({x['pct']:.2f}%)"

    lines = [
        "# LiteMAS v1 · Ma trận và kết quả đã đối chiếu",
        "",
        "[Hướng dẫn cho nhóm](../../docs/LITEMAS_TEAM_VI.md) · [51 ô và phí từng ô](matrix.csv) · "
        "[Kết quả đã có](results.csv) · [Theo task](paired.csv) · [Dự toán](budget.csv) · [Kiểm tra](checks.json)",
        "",
        "Mỗi hàng là một cấu hình. Dấu — là chưa có kết quả phù hợp. Điểm đã điền là **kế thừa** từ trace cũ. "
        "Chưa có lượt chạy mới với v1. API-Bank và ToolSandbox dùng End Task Pass, τ² dùng reward native. "
        "Single trên API-Bank dùng 30 bước. Hai cột ToolSandbox có phần trùng nhau, chỉ tính phí một lần.",
        "",
        "| Phương pháp | Decision model | API-Bank 242 | ToolSandbox test 73 | ToolSandbox 129 | τ² 200 |",
        "|---|---|---:|---:|---:|---:|"]
    for method, router in ARMS:
        points = [score(b, method, router, s) for b, s in
                  [("apibank", "242"), ("toolsandbox", "73"), ("toolsandbox", "129"), ("tau2", "200")]]
        if method == SO:
            points[2] = "Không áp dụng"
        lines.append("| " + " | ".join([method, router or "·", *points]) + " |")
    lines += ["", "## Ngân sách inference một lượt, USD", "",
              "| Benchmark | Ô kế thừa | Lượt còn lại | API | GPU | Cần thêm | Dự phòng +30% | Chỉ 12 cấu hình decision | Chạy mới toàn bộ |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for x in budget:
        lines.append(f"| {NAMES.get(x['benchmark'], 'Tổng')} | {x['inherited']}/{x['cells']} | {x['pending']} | "
                     + " | ".join(f"{x[k]:.2f}" for k in ("api","gpu","total","buffer30","decision_arms","fresh"))+" |")
    lines += ["", "Cột chỉ 12 cấu hình tính phần còn thiếu của ba workflow × bốn model, đã gồm GPU. "
              "Chạy mới toàn bộ cũng giả định đã có handbook. Các số được làm tròn sau khi cộng. "
              "Đây là dự toán theo trace, chưa gồm fit, công cụ ngoài và phát sinh. "
              "Xem [giả định và giới hạn](../../docs/LITEMAS_TEAM_VI.md) trước khi đặt hạn mức.",
              "", "Nếu chạy mới cả 36 ô decision để cùng thời điểm và cùng phiên bản, "
              f"phí dự kiến là **{budget[-1]['decision_fresh']:.2f} USD**. "
              f"Nếu giữ các baseline đã có và bổ sung mọi baseline còn thiếu, tổng này thành "
              f"**{budget[-1]['total'] + budget[-1]['decision_fresh'] - budget[-1]['decision_arms']:.2f} USD**.",
              "", "## Chỉ tham khảo", "",
              "| Benchmark | Cấu hình | Kết quả | API đã ghi nhận (USD) |",
              "|---|---|---:|---:|"]
    for (b, m, r, s), x in HISTORY.items():
        if x["status"] == "reference":
            lines.append(f"| {NAMES[b]} | {m} {r} | {x['passed']}/{s} ({x['pct']:.2f}%) | {x['observed_usd']:.5f} |")
    lines += ["", "Single 10 là đối chứng ngân sách. DeepSeek 1017 có giới hạn đầu ra riêng. "
              "SkillOrchestra 13 là validation và 86 là validation cộng test. Jev 1.13 khác checkpoint. "
              "Không cộng các tập con vào tổng. Không dùng coverage Train-100 làm ETP.",
              "", "Tệp tạo bằng [build_experiment_matrix.py](../../scripts/build_experiment_matrix.py). "
              "Ghi kết quả mới ở thư mục riêng để bảo toàn bản kiểm kê này.", ""]
    return "\n".join(lines)


def main():
    from routerlab.litemas.frozen import verify
    if not __debug__:
        raise RuntimeError("Run without -O")
    CHECKS["locked_files"] = len(verify()["files"])
    rows = plan(api_bank(), toolsandbox(), tau2())
    budget = budgets(rows)
    results = [dict(benchmark=b, method=m, router=r, split=s, **v) for (b,m,r,s),v in HISTORY.items()]
    assert len(PAIRS) == sum(x["n"] for x in results)
    OUT.mkdir(exist_ok=True, parents=True)
    for name, table in [("matrix",rows), ("results",results), ("paired",PAIRS), ("budget",budget)]:
        save(name+".csv", table)
    (OUT/"checks.json").write_text(json.dumps(CHECKS, indent=2, ensure_ascii=False)+"\n", encoding="utf8")
    (OUT/"README.md").write_text(report(rows, budget), encoding="utf8")
    print(budget)


if __name__ == "__main__":
    main()
