"""Render agent card từ agent_cards.yaml theo một template cố định.

Dùng:
  python render_cards.py agent_cards.yaml --format text
  python render_cards.py agent_cards.yaml --format json --ids W_A W_B W_E
  python render_cards.py agent_cards.yaml --format json --shuffle-seed 3

Mô tả được SINH từ các trường, không viết tay, để mọi card song song và không thể
cài gợi ý (C6). Trường `role` và `model` không được render cho orchestrator.
Nếu Jev/Laya cần định dạng riêng, viết adapter đọc output JSON này; không sửa nội dung.
"""
import argparse
import json
import random
import sys

import yaml

TEMPLATE_VERSION = "t1"

SPEC_TEXT = {
    "code": "code-specialized",
    "general": "general-purpose",
}

STRATEGY_TEXT = {
    "direct": "Writes the Python function directly, without a plan; uses fewer output tokens.",
    "plan_then_code": "Writes a short step-by-step plan first, then the Python function; uses more output tokens.",
}


def fmt_size(size_b):
    return f"{size_b:g}"


def article(size_text):
    # "an 8B", "an 11B", "an 18B"; còn lại "a"
    return "An" if size_text.startswith(("8", "11", "18")) else "A"


def render_description(card):
    size = fmt_size(card["size_b"])
    return (
        f"{article(size)} {size}B-parameter {SPEC_TEXT[card['specialization']]} model "
        f"({card['family']}). {STRATEGY_TEXT[card['strategy']]} "
        f"Relative cost per token: {card['relative_cost']}."
    )


def render(cards):
    return [{"id": c["id"], "description": render_description(c)} for c in cards]


def load(path):
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cards_file")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--ids", nargs="*", help="Chỉ render các worker trong pool đã chọn")
    ap.add_argument("--shuffle-seed", type=int, help="Xáo thứ tự card (kiểm tra thiên lệch vị trí)")
    args = ap.parse_args()

    data = load(args.cards_file)
    if data.get("template_version") != TEMPLATE_VERSION:
        sys.exit(f"template_version trong YAML ({data.get('template_version')}) != {TEMPLATE_VERSION}")

    cards = data["cards"]
    if args.ids:
        missing = set(args.ids) - {c["id"] for c in cards}
        if missing:
            sys.exit(f"Không có id: {sorted(missing)}")
        cards = [c for c in cards if c["id"] in args.ids]
    if args.shuffle_seed is not None:
        cards = cards[:]
        random.Random(args.shuffle_seed).shuffle(cards)

    out = render(cards)
    if args.format == "json":
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        for item in out:
            print(f"{item['id']}: {item['description']}")


if __name__ == "__main__":
    main()
