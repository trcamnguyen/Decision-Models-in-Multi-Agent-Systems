"""Token planning on historical prefixes only. No model requests or environment calls."""
import argparse
import csv
import json
from pathlib import Path
from tokenizers import Tokenizer

from run_apibank_skill import BASE, so, read, digest, handbook, episode
from fit_apibank_skill import REPORT, SOURCE

TOKENIZER = Path.home()/(".cache/huggingface/hub/models--Qwen--Qwen2.5-Coder-3B-Instruct/"
                         "snapshots/488639f1ff808d1d3d0ba301aef8c11461451ec5/tokenizer.json")
# USD per million tokens, historical planning rates, not a quote.
PRICES = {"worker":(.085,.125), "gemini":(.75,3.75), "control":(.75,3.75),
          "jev":(.042,0), "nemotron":(.042,0)}


def traces(part, book):
    if part == "test":
        root = BASE/"etp_s42_single30_242"
        locked, folder = read(root/"audit/locked.json"), root/"single"
        if len(locked) != 242 or set(locked) != set(read(root/"inputs.json")):
            raise ValueError("Incomplete test archive")
        ids = sorted(locked)
    else:
        folder = SOURCE/"jev"
        locked, ids = read(folder/"locked.json"), book["validation"]
    for uid in ids:
        path = folder/(uid+".json")
        if digest(path.read_bytes()) != locked[uid]:
            raise ValueError(f"Unverified prefix {path}")
        t = read(path)
        if t["episode"] != uid:
            raise ValueError("Bad trace ID")
        yield t


def count(tokenizer, obj):
    return len(tokenizer.encode(json.dumps(obj, ensure_ascii=False, separators=(",",":")),
                                add_special_tokens=False).ids)


def estimate(archive, book, tokenizer, scenario):
    # Low: no verify. Central: one verify per episode. Stress: one before each non-final action.
    usage = {k:[0,0,0,0] for k in so.ROUTERS}
    calls = 0
    for trace in archive:
        histories = {k:[] for k in so.ROUTERS}
        for i, step in enumerate(trace["steps"][:episode.ACTION_LIMIT]):
            event = trace["events"][step["event_range"][0]]
            task = dict(event["state"]["task"], actions_remaining=episode.ACTION_LIMIT-i)
            name = step["action"].get("name")
            final = name == "Finish" or task["actions_remaining"] == 1
            mode = "answer" if final else "search" if name == "ToolSearcher" else "act"
            extra = not final and (scenario=="stress" or (scenario=="central" and i==0))
            drafts = []
            for m in (["verify",mode] if extra else [mode]):
                role = so.ROLES[m][0]
                remaining = so.etp30.PER_ACTION-len(drafts)
                contract = so.contract(task, remaining)
                calls += 1
                output = step["prediction"]["call"] or ""
                for k, history in histories.items():
                    state = so.context(task, book["prompt"], history, drafts, remaining)
                    url, body = so.route_request(k, contract, state)
                    instruction = so.MODES[m]
                    if k == "gemini":
                        instruction += " Check the prior results for the relevant entity and use the exact parameter names and values. Report any unresolved dependency."
                    _, worker = so.worker_request(task, drafts, m, role, instruction)
                    u = usage[k]
                    u[0] += count(tokenizer, body)
                    u[1] += (556 if scenario=="stress" else 128 if k=="gemini" else 48) if url==so.CHAT else 0
                    u[2] += count(tokenizer, worker)
                    u[3] += count(tokenizer, output)
                    history.append(dict(mode=m, worker=role, instruction=instruction, action_index=i))
                drafts.append(dict(author=role, mode=m, call=output, released=m!="verify"))
    for key, (ri,ro,wi,wo) in usage.items():
        r = (ri*PRICES[key][0]+ro*PRICES[key][1])/1e6
        w = (wi*PRICES["worker"][0]+wo*PRICES["worker"][1])/1e6
        yield dict(router=key,scenario=scenario,tasks=len(archive),dispatches=calls,router_input=ri,
                   router_output=ro,worker_input=wi,worker_output=wo,router_usd=round(r,7),
                   worker_usd=round(w,7),usd=round(r+w,7))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--tokenizer", type=Path, default=TOKENIZER)
    args = cli.parse_args()
    tokenizer = Tokenizer.from_file(str(args.tokenizer))
    book = handbook()
    rows = []
    for part in ("validation","test"):
        archive = list(traces(part, book))
        for scenario in ("low","central","stress"):
            for row in estimate(archive, book, tokenizer, scenario):
                rows.append(dict(split=part, **row))
                print(part,scenario,row["router"],row["dispatches"],row["usd"],flush=True)
    with (REPORT/"estimates.csv").open("w", encoding="utf8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


if __name__=="__main__":
    main()
