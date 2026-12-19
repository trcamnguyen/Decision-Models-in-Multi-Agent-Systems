"""Offline controls for the historical adapter, no model traffic."""
from collections import Counter
from pathlib import Path

from routerlab.apibank.data import build, read, save
from routerlab.apibank.native import native, reference


def controls(p, alternate_token):
    call = reference(p)
    yield "gold", call
    yield "wrong_name", "[Other" + call[1:]
    yield "junk", call[:-2] + ", garbage)]"
    target = p.target
    args = target["param_dict"]
    if args:
        key = next(iter(args))
        yield "duplicate", call.replace("(", f"({key}='wrong', ", 1)
    if target["api_name"] == "EmailReminder":
        yield "wrong_message", call.replace(args["content"], "The meeting has been cancelled.")
    if target["api_name"] in ("AddAgenda", "AddReminder"):
        yield "wrong_account", call.replace(args["token"], alternate_token)
    if target["api_name"] == "GetUserToken":
        yield "wrong_password", call.replace("password='" + args["password"] + "'", "password='incorrect'")
    if target["api_name"] == "Calculator":
        yield "wrong_formula", "[Calculator(formula='23456+789')]"


def main():
    root = Path("runs/apibank").resolve()
    manifest, batch = build(root)
    if manifest != read(Path("manifests/apibank_jev_s42.json")):
        raise ValueError("Manifest mismatch")
    tokens = sorted({p.target["param_dict"]["token"] for p in batch if "token" in p.target["param_dict"]})
    results = {}
    with native(root) as (_, score):
        for i, p in enumerate(batch):
            alternate = next(t for t in tokens if t != p.target["param_dict"].get("token"))
            results[p.key] = {case: score(p, text)["correct"] for case, text in controls(p, alternate)}
            if i % 100 == 0:
                print(i, flush=True)
    save(root / "validation/legacy.json", results)
    print("tested", Counter(k for r in results.values() for k in r))
    print("accepted", Counter(k for r in results.values() for k in r if r[k]))


if __name__ == "__main__":
    main()
