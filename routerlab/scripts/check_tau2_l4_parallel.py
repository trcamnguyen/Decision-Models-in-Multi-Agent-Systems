"""Optional synthetic load check. Uses only the authenticated Qwen endpoint."""
import argparse
import json
import os
import secrets
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from routerlab.telecom.endpoints import modal_endpoint

import requests
from dotenv import load_dotenv


def endpoint():
    url = modal_endpoint("qwen35-2b")
    if url.startswith("https://unconfigured.invalid"):
        raise ValueError("Set TAU2_MODAL_WORKSPACE before contacting Modal")
    return url


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run", action="store_true", help="Start a billable L4 load check")
    mode.add_argument("--ready", action="store_true", help="Start L4 and check readiness without generating text")
    parser.add_argument("--jobs", type=int, choices=range(1, 9), default=5)
    args = parser.parse_args()
    if not args.run and not args.ready:
        print("Dry run. Add --run to submit 8 synthetic requests with", args.jobs, "workers.")
        return
    root = Path(__file__).resolve().parents[1]
    for path in (root / ".env", root.parent / ".env"):
        load_dotenv(path, override=False)
    url = endpoint()
    headers = {"Authorization": "Bearer " + os.environ["MODAL_PROXY_TOKEN"]}
    if args.ready:
        start = time.monotonic()
        response = requests.get(url + "/models", headers=headers, timeout=550, allow_redirects=False)
        response.raise_for_status()
        if not any(m["id"] == "Qwen/Qwen3.5-2B" and m["max_model_len"] >= 65536
                   for m in response.json()["data"]):
            raise SystemExit("Unexpected model or context length")
        print("Qwen3.5-2B ready in", round(time.monotonic() - start, 2), "seconds")
        return
    # Prevent a previous batch's long prefixes from skewing concurrency comparisons.
    batch = secrets.token_hex(6)
    tool = {"type": "function", "function": {"name": "lookup_order", "description": "Look up an order by ID.",
            "parameters": {"type": "object", "properties": {"order_id": {"type": "string"}},
                           "required": ["order_id"]}}}

    def request(i):
        code = f"AB{1280+i}"
        n = [34000, 25000, 20000, 16000, 16000, 14000, 12000, 10000][i]
        context = f"Reference {batch}-{i}. Ignore the following padding.\n" + " data" * n
        prompt = context + f"\nEnd padding. Call lookup_order now for order {code}. Return only the tool call."
        body = dict(model="Qwen/Qwen3.5-2B", messages=[dict(role="user", content=prompt)],
                    temperature=0, max_tokens=96, tools=[tool], tool_choice="auto",
                    chat_template_kwargs={"enable_thinking": False})
        start = time.monotonic()
        response = requests.post(url + "/chat/completions", headers=headers, json=body,
                                 timeout=360, allow_redirects=False)
        response.raise_for_status()
        data = response.json()
        calls = data["choices"][0]["message"].get("tool_calls") or []
        ok = (len(calls) == 1 and calls[0]["function"]["name"] == "lookup_order"
              and json.loads(calls[0]["function"]["arguments"]) == {"order_id": code})
        return data["usage"]["prompt_tokens"], round(time.monotonic() - start, 2), ok

    start = time.monotonic()
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        results = list(pool.map(request, range(8)))
    print("prompt tokens, seconds, correct tool call", results)
    print("batch seconds", round(time.monotonic() - start, 2))
    if not all(ok for _, _, ok in results):
        raise SystemExit("Unexpected tool output")


if __name__ == "__main__":
    main()
