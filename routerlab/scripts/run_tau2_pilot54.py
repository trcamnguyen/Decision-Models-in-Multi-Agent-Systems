"""Fresh Dual run on the published manifests, independent of historical private traces."""
import argparse
import json
import os
from pathlib import Path
from unittest.mock import patch

import run_tau2_global_single as single
import run_tau2_global_dynamic as v1
import run_tau2_global_v2 as v2
import run_tau2_global_v3 as v3
import run_tau2_global_v31 as v31
import run_tau2_global_v32 as v32
import run_tau2_jev_litemas as core

ARMS = {"single": single, "v1": v1, "v2": v2, "v3": v3, "v31": v31, "v32": v32, "core": core}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arm", choices=ARMS, default="core")
    parser.add_argument("--run", action="store_true", help="Use configured paid APIs and Modal")
    parser.add_argument("--limit", type=int, choices=range(1, 55), default=54,
                        help="Number of tasks from the start of the fixed order, including completed tasks")
    args = parser.parse_args()
    for path in (single.ROOT/".env", single.ROOT.parent/".env"):
        single.load_dotenv(path, override=False)
    protocol, plan = single.prepare()
    jobs = plan["dual"]
    if single.digest(v1.LOCK) != v1.LOCK_HASH:
        raise ValueError("Unexpected published baseline manifest")
    ids = [job[1] for job in jobs]
    if len(ids) != 54 or ids != list(single.read(v1.LOCK)["scores"]) or ids != protocol["order"]:
        raise ValueError("Pilot54 membership or order changed")
    if not core.core.WRITES <= {t.name for t in single.bundles("dual")[1]}:
        raise ValueError("Invalid write catalog")
    module = ARMS[args.arm]
    out = single.ROOT/"runs"/"tau2_reproduction"/args.arm
    location = out/"shared" if args.arm == "v2" else out
    files = [Path(__file__), *Path(__file__).parent.glob("run_tau2_global*.py"),
             Path(core.__file__), *list((single.ROOT/"src/routerlab").glob("tau2*.py")),
             single.ROOT/"src/routerlab/decision_models.py"]
    protocol.update(arm=args.arm, sources={
        f.resolve().relative_to(single.ROOT).as_posix(): single.digest(f) for f in files})
    protocol = json.loads(json.dumps(protocol))
    target = out/"protocol.json"
    if target.exists() and single.read(target) != protocol:
        raise ValueError("Run protocol differs from the one on disk")
    if not target.exists() and location.exists() and any(location.iterdir()):
        raise ValueError("Run directory already has data without a protocol")
    pending = [j for j in jobs[:args.limit] if not (location/"dual"/j[1]/"result.json").exists()]
    print(args.arm, "pending", len(pending), "of", args.limit, flush=True)
    if not args.run or not pending:
        return 0
    if single.ENDPOINT.startswith("https://unconfigured.invalid") or not all(
            os.getenv(k) for k in ("MODAL_PROXY_TOKEN", "OPENROUTER_API_KEY")):
        raise ValueError("Set TAU2_MODAL_WORKSPACE, MODAL_PROXY_TOKEN and OPENROUTER_API_KEY before launch")
    if not target.exists():
        single.save(target, protocol)
    with patch.object(module, "OUT", out):
        for job in pending:
            result = module.play("shared", job) if args.arm == "v2" else module.play(job)
            print(*result, flush=True)
            if result[1] is None:
                return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
