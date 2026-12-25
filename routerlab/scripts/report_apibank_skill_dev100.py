"""Offline recheck for the paired Dev-100 evaluation. No ETP labels."""
from collections import Counter
import csv
from math import isclose
from statistics import mean

from run_apibank_skill_dev100 import (RUN, ROOT, ROUTERS, PairedClient, read, save,
                                     dev, so, digest, handbook, episode, BOOK)

REPORT = ROOT/"reports/apibank_skillorchestra/dev100"


def write_csv(filename, rows):
    with (REPORT/filename).open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def audit():
    tasks, banks, fixtures = dev.load()
    book = handbook()
    cfg, meter = read(RUN/"protocol.json"), read(RUN/"meter.json")
    assert cfg["handbook"] == digest(BOOK.read_bytes()) and not meter["pending"]
    assert len(cfg["ids"]) == len(tasks) == 100 and set(cfg["ids"]) == set(tasks)
    assert cfg["inputs"] == episode.fingerprint(tasks)
    rows, req_ids, hashes = [], set(), {}
    for name in ROUTERS:
        assert {p.stem for p in (RUN/name).glob("*.json")} == set(tasks)
        for uid, t in sorted(tasks.items()):
            path = RUN/name/(uid+".json")
            data = read(path)
            assert (uid,name,t["initial"]) == (data["episode"],data["mode"],data["initial"])
            assert data["handbook_sha256"] == book["prompt_sha256"] and data["etp"] is None
            hashes[f"{name}/{uid}"] = digest(path.read_bytes())
            env = dev.Replay(t,banks.get(str(t["level"]),{}),fixtures[uid])
            journal = RUN/"journal"/name/uid
            # Missing prefixes cannot reach a live endpoint because the ledger is absent.
            client = PairedClient(None,journal)
            repeat = so.run(env,t["initial"],name,book["prompt"],client)
            for k in ("events","steps","dispatches","answer","stop","generations"):
                if data[k] != repeat[k]:
                    raise ValueError((uid,name,k))
            assert dev.summarize(repeat,fixtures[uid]) == data["proxy"]
            calls = data["events"]
            assert len(calls) == len(list(journal.glob("*.json"))) == 2*data["generations"] <= 60
            assert len(data["steps"]) <= 10
            assert all(0 < len(s["prediction"]["drafts"]) <= 6 for s in data["steps"])
            for e in calls:
                rid = e["response"]["id"]
                assert rid and rid not in req_ids
                req_ids.add(rid)
                assert e["usd"] >= 0
            cost = sum(e["usd"] for e in calls)
            assert isclose(data["usd"],cost)
            router_fee = sum(e["usd"] for e in calls if e["kind"]=="router")
            proxy = data["proxy"]
            modes = Counter(d["mode"] for d in data["dispatches"])
            rows.append(dict(router=name,task=uid,level=t["level"],
                subset="fit80" if uid in book["fit"] else "validation20",
                coverage=int(proxy["reference_covered"]),finish=int(proxy["finish"]),
                covered_and_finished=int(proxy["reference_covered"] and proxy["finish"]),
                stop=data["stop"], actions=len(data["steps"]),generations=data["generations"],
                **{m:modes[m] for m in so.MODES}, seconds=data["seconds"],
                resumed=data["prefix_replayed"],router_usd=router_fee,
                worker_usd=cost-router_fee,usd=cost,sha256=hashes[f"{name}/{uid}"]))
    assert len(req_ids)==meter["requests"]
    assert isclose(sum(r["usd"] for r in rows),meter["usd"],abs_tol=1e-10)
    return rows, hashes

def aggregate(rows):
    for name in ROUTERS:
        for group in ("fit80","validation20","all100","L1","L2","L3"):
            part = [r for r in rows if r["router"]==name and group in
                    ("all100",r["subset"],"L"+str(r["level"]))]
            totals = {k:sum(r[k] for r in part) for k in (
                "coverage","finish","covered_and_finished","generations","actions","search","act",
                "verify","answer","resumed","router_usd","worker_usd","usd")}
            yield dict(router=name,group=group,n=len(part),**totals,
                       repeat=sum(t["stop"]=="repeat" for t in part),
                       mean_seconds_no_resume=mean(t["seconds"] for t in part if not t["resumed"]))


def main():
    if not __debug__:
        raise ValueError("Run with assertions")
    rows, hashes = audit()
    summary = list(aggregate(rows))
    REPORT.mkdir(parents=True, exist_ok=True)
    lock=REPORT/"locked.json"
    if lock.exists() and read(lock)!=hashes:
        raise ValueError("Trace drift")
    save(lock,hashes)
    write_csv("episodes.csv",rows)
    write_csv("summary.csv",summary)
    lines = [
        "# SkillOrchestra-DM trên API-Bank Train-100",
        "",
        "Hai router dùng chung Qwen3.5-9B, cùng handbook và cùng 100 task replay. Không dùng Progress. "
        "80 task đã cung cấp trace để ước lượng năng lực trong handbook. 20 task tách khỏi fit này "
        "cũng từng dùng trong phát triển LiteMAS. Chưa chạy tập ETP-242.",
        "",
        "Coverage đếm task thực hiện thành công đủ các API trong fixture. Finish đếm task có câu trả lời cuối. "
        "Cột Cả hai yêu cầu cùng đạt trên một task. Các chỉ số này không kiểm chứng nội dung câu trả lời và không phải ETP.",
        "",
        "| Router | Nhóm | Coverage | Finish | Cả hai | Dừng do lặp | Phí router | Phí worker | Tổng USD |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in summary:
        n=r["n"]
        lines.append(f"| {r['router']} | {r['group']} | {r['coverage']}/{n} | {r['finish']}/{n} "
                     f"| {r['covered_and_finished']}/{n} | {r['repeat']} | {r['router_usd']:.6f} "
                     f"| {r['worker_usd']:.6f} | {r['usd']:.6f} |")
    lookup={(r["router"],r["task"]):r for r in rows}
    lines.append("")
    for col in ("coverage","covered_and_finished"):
        pairs=Counter(tuple(lookup[k,uid][col] for k in ROUTERS) for uid in read(RUN/"protocol.json")["ids"])
        lines.append(f"- {col} có {pairs[1,1]} task cùng đạt, {pairs[1,0]} chỉ Jev đạt, "
                     f"{pairs[0,1]} chỉ Nemotron đạt và {pairs[0,0]} cùng trượt.")
    meter=read(RUN/"meter.json")
    lines.extend(["",f"Tổng {len(rows)} lượt, {meter['requests']} phản hồi có ID riêng, "
                  f"{meter['usd']:.8f} USD cho router và worker. Đã phát lại offline và kiểm tra toàn bộ trace. "
                  "Các nhóm và cấp độ là những cách chia cùng một tập, không cộng dồn.",
                  "", "Windows gián đoạn ghi sổ sau 114 lượt. Đối soát 798 phản hồi với số dư trước khi tiếp tục. "
                  "Đã dùng lại phản hồi lưu sẵn. Thời gian trung bình trong CSV chỉ tính lượt không phải khôi phục.",
                  "", "[Chi tiết](episodes.csv) · [Tổng hợp](summary.csv) · [Hash trace](locked.json) · "
                  "[Thiết kế](../README.md)", ""])
    (REPORT/"README.md").write_text("\n".join(lines),encoding="utf8")
    print("\n".join(lines[8:]))


if __name__=="__main__":
    main()
