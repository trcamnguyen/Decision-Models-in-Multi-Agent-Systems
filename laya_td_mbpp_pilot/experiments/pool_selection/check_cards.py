"""Kiểm tra tự động tính chất P1–P4 của agent card.

Dùng:
  python check_cards.py agent_cards.yaml --workers workers.yaml
  python check_cards.py agent_cards.yaml --workers workers.yaml --tokenizer Qwen/Qwen2.5-7B-Instruct

workers.yaml là config worker THẬT mà framework nạp (xem workers.example.yaml).
Nếu config của repo có dạng khác, chỉ cần sửa hàm load_workers().
Thoát với mã 1 nếu có lỗi (dùng được trong CI).
"""
import argparse
from pathlib import Path
import re
import sys

import yaml

from render_cards import render_description

ALLOWED_KEYS = {"id", "role", "model", "family", "size_b", "specialization", "strategy", "relative_cost"}
VISIBLE_KEYS = ("family", "size_b", "specialization", "strategy", "relative_cost")
FORBIDDEN = [
    r"\bbest\b", r"\bbetter\b", r"\bstrong(er|est)?\b", r"\bweak(er|est)?\b", r"\bexpert\b",
    r"\bexcellent\b", r"\bgood at\b", r"\baccura(te|cy)\b", r"\breliable\b", r"\brecommend",
    r"\bpass(es|ed)?\b", r"\bscore", r"%", r"\bmbpp\b", r"\bbenchmark",
]
PARITY_RATIO = 1.2

errors, warnings = [], []


def err(msg):
    errors.append(msg)


def load_workers(path):
    """Trả về {worker_id: {"model": ..., "prompt_id": ...}}.

    Nạp qua chính hàm của framework (slm_mas.workers.pool.load_pool_config), để P1 kiểm tra
    đúng config mà đường chạy batch và orchestrator dùng (configs/pool_workers.yaml).
    """
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
    from slm_mas.workers.pool import load_pool_config
    raw = load_pool_config(path)
    return {w["id"]: {"model": w["model"], "prompt_id": w["prompt_id"]} for w in raw["workers"]}


def count_tokens(texts, tokenizer_name):
    if tokenizer_name:
        try:
            from transformers import AutoTokenizer
            tok = AutoTokenizer.from_pretrained(tokenizer_name)
            return [len(tok.encode(t)) for t in texts], "token"
        except Exception as e:  # noqa: BLE001
            warnings.append(f"Không nạp được tokenizer ({e}); dùng số từ thay thế")
    return [len(t.split()) for t in texts], "từ"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cards_file")
    ap.add_argument("--workers", help="Config worker thật để kiểm tra P1")
    ap.add_argument("--tokenizer", help="Tên tokenizer HF để đo P3 (mặc định đếm từ)")
    args = ap.parse_args()

    with open(args.cards_file, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    cards, strategies = data["cards"], data["strategies"]

    # ---- Schema
    for c in cards:
        extra = set(c) - ALLOWED_KEYS
        missing = ALLOWED_KEYS - set(c)
        if extra:
            err(f"[schema] {c.get('id')}: trường ngoài schema {sorted(extra)} (nguy cơ rò rỉ, C6)")
        if missing:
            err(f"[schema] {c.get('id')}: thiếu trường {sorted(missing)}")
    if errors:
        report()

    # ---- P1: khớp sự thật
    min_size = min(c["size_b"] for c in cards)
    for c in cards:
        expected = round(c["size_b"] / min_size, 1)
        if abs(c["relative_cost"] - expected) > 1e-9:
            err(f"[P1] {c['id']}: relative_cost={c['relative_cost']} nhưng công thức cho {expected}")
        is_coder = "coder" in c["model"].lower()
        if is_coder != (c["specialization"] == "code"):
            err(f"[P1] {c['id']}: specialization={c['specialization']} không khớp tên model {c['model']}")
        if c["strategy"] not in strategies:
            err(f"[P1] {c['id']}: strategy '{c['strategy']}' không có trong mục strategies")
    if args.workers:
        workers = load_workers(args.workers)
        for c in cards:
            w = workers.get(c["id"])
            if w is None:
                err(f"[P1] {c['id']}: không có trong config worker")
                continue
            if w["model"] != c["model"]:
                err(f"[P1] {c['id']}: card ghi {c['model']} nhưng worker nạp {w['model']}")
            if w["prompt_id"] != strategies.get(c["strategy"]):
                err(f"[P1] {c['id']}: strategy {c['strategy']} -> {strategies.get(c['strategy'])} "
                    f"nhưng worker dùng prompt {w['prompt_id']}")
        for wid in set(workers) - {c["id"] for c in cards}:
            warnings.append(f"[P1] worker {wid} có trong config nhưng không có card")
    else:
        warnings.append("[P1] Bỏ qua so khớp với config worker thật (chưa truyền --workers)")

    # ---- P2: không rò rỉ (quét mô tả render ra)
    descs = {c["id"]: render_description(c) for c in cards}
    for cid, d in descs.items():
        for pat in FORBIDDEN:
            if re.search(pat, d, flags=re.IGNORECASE):
                err(f"[P2] {cid}: mô tả chứa từ cấm /{pat}/: {d}")
        if c_role := next(c["role"] for c in cards if c["id"] == cid):
            if c_role.lower() in d.lower():
                err(f"[P2] {cid}: role nội bộ '{c_role}' lọt vào mô tả")

    # ---- P3: song song về độ dài
    lens, unit = count_tokens(list(descs.values()), args.tokenizer)
    ratio = max(lens) / min(lens)
    print(f"[P3] độ dài mô tả ({unit}): " + ", ".join(f"{i}={n}" for i, n in zip(descs, lens))
          + f" | max/min = {ratio:.2f}")
    if ratio > PARITY_RATIO:
        err(f"[P3] max/min = {ratio:.2f} > {PARITY_RATIO}")

    # ---- P4: phân biệt được
    ids = [c["id"] for c in cards]
    if len(ids) != len(set(ids)):
        err("[P4] trùng id")
    seen = {}
    for c in cards:
        key = tuple(c[k] for k in VISIBLE_KEYS)
        if key in seen:
            err(f"[P4] {c['id']} và {seen[key]} giống hệt nhau ở mọi trường hiển thị")
        seen[key] = c["id"]

    report()


def report():
    for w in warnings:
        print("CẢNH BÁO", w)
    for e in errors:
        print("LỖI", e)
    print("KẾT QUẢ:", "ĐẠT" if not errors else f"KHÔNG ĐẠT ({len(errors)} lỗi)")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
