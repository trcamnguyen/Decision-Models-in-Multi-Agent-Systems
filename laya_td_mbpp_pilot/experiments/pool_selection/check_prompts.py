"""GĐ1 – kiểm tra prompt MBPP+: có ví dụ assert, và prompt_tokens + max_new_tokens <= max_model_len.

Dựng prompt bằng đúng hàm của framework (build_messages + chat_token_ids) với tokenizer ghim revision.
Ghi kết quả ra prompt_check.json. Thoát mã 1 nếu có vi phạm.
Dùng: python check_prompts.py [--workers W_A W_B ...]
"""
import argparse
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "src"))
from slm_mas.workers.pool import build_messages, chat_token_ids, load_pool_config, load_template, worker_spec  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default=str(HERE.parents[1] / "data/private/mbpp_plus.jsonl"))
    ap.add_argument("--workers", nargs="*")
    args = ap.parse_args()
    config = load_pool_config()
    rows = [json.loads(l) for l in Path(args.dataset).read_text(encoding="utf-8").splitlines() if l.strip()]
    no_assert = [r["task_id"] for r in rows if "assert" not in r["prompt"]]
    limit = config["generation"]["max_model_len"]
    from transformers import AutoTokenizer
    report, bad = {"n_tasks": len(rows), "tasks_without_assert": no_assert, "max_model_len": limit, "workers": {}}, []
    for wid in args.workers or [w["id"] for w in config["workers"]]:
        spec = worker_spec(config, wid)
        try:
            tok = AutoTokenizer.from_pretrained(spec["model"], revision=spec["revision"])
        except Exception as error:  # noqa: BLE001 - gated model without token
            report["workers"][wid] = {"status": "tokenizer_unavailable", "error": type(error).__name__}
            continue
        template = load_template(config, spec["prompt_id"])
        lengths = {r["task_id"]: len(chat_token_ids(tok, build_messages(config, spec["prompt_id"], r["prompt"], template)))
                   for r in rows}
        worst = max(lengths, key=lengths.get)
        over = [t for t, n in lengths.items() if n + spec["max_new_tokens"] > limit]
        bad += [(wid, t) for t in over]
        report["workers"][wid] = {"status": "ok", "max_prompt_tokens": lengths[worst], "worst_task": worst,
                                  "max_new_tokens": spec["max_new_tokens"], "over_limit": over}
        print(wid, report["workers"][wid])
    (HERE / "prompt_check.json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")
    print("tasks without assert:", len(no_assert))
    sys.exit(1 if no_assert or bad else 0)


if __name__ == "__main__":
    main()
