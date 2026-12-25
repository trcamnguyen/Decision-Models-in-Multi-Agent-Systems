"""Read-only by default. Archive the matched protocol without any paid entry point."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "configs/litemas/toolsandbox.review1.release.json"
SOURCE = ROOT / "runs/litemas_v2_1/ts_review1_test_s42"
REPORT = ROOT / "reports/toolsandbox_sr_v21/test_review1"
BUNDLE = ROOT / "reports/toolsandbox_sr_v21/toolsandbox-review1-source.zip"
PROTOCOL = "365b5ce7345dce284916a185d0d2103b79e9c63ec50896059c2272fd3d54a211"


def read(path):
    return json.loads(path.read_bytes())


def sha(data):
    return hashlib.sha256(data).hexdigest()


def require(ok, label):
    if not ok:
        raise ValueError(str(label))


def inputs():
    files = set()
    for name in ("v1", "v2.offline", "ts_review1"):
        path = ROOT / f"configs/litemas/{name}.lock.json"
        files.add(path)
        if name == "ts_review1":
            require(sha(path.read_bytes()) == PROTOCOL, name)
        for rel, expected in read(path)["files"].items():
            item = ROOT / rel
            data = item.read_bytes()
            if name != "ts_review1":
                data = data.replace(b"\r\n", b"\n")
            require(sha(data) == expected, rel)
            files.add(item)
    for pattern in (
        "src/routerlab/toolsandbox/*.py", "tests/test_ts_*.py", "tests/test_v2_protocol.py",
        "scripts/audit_ts_sr_pilot.py", "scripts/ts_review1_packets.py", "scripts/audit_ts_review1_result.py",
        "scripts/verify_toolsandbox_release.py", "scripts/audit_ts_combined.py", "scripts/audit_ts_delivery.py",
        "scripts/report_thesis_status.py", "docs/TOOLSANDBOX_REVIEW1_FREEZE_VI.md",
    ):
        found = list(ROOT.glob(pattern))
        require(found, pattern)
        files.update(found)
    return {x.relative_to(ROOT).as_posix():sha(x.read_bytes()) for x in sorted(files)}


def evidence():
    protocol = read(SOURCE/"protocol.json")
    audit = read(REPORT/"audit.json")
    require(protocol["seal"] == audit["seal"] == PROTOCOL, "seal")
    require(protocol["queue"] == read(ROOT/"configs/litemas/ts_review1.lock.json")["queue"], "schedule")
    for rel,digest in audit["hashes"].items():
        require(sha((REPORT/rel).read_bytes()) == digest, rel)
    with (REPORT/"episodes.csv").open(encoding="utf-8-sig") as src:
        rows = list(csv.DictReader(src))
    require(len(rows) == len({r["sha"] for r in rows}) == 657, "coverage")
    receipts = {}
    for record, ctx in zip(rows, protocol["queue"], strict=True):
        path = SOURCE / record["episode"]
        require(read(path/"context.json") == ctx, path)
        require([record[k] for k in ("method","router","task")] == [ctx[k] for k in ("method","router","task")], path)
        expected = read(path/"locked.json")
        require(expected["trace.json"] == record["sha"], path)
        require({"attempt.json","responses.jsonl","metrics.json","evaluation.json","context.json"} <= expected.keys(),path)
        for name,digest in expected.items():
            require(Path(name).name == name and sha((path/name).read_bytes()) == digest, path/name)
        receipts[path.name] = sha((path/"locked.json").read_bytes())
    return dict(audit=sha((REPORT/"audit.json").read_bytes()), count=len(receipts),
                receipts=sha(json.dumps(receipts,sort_keys=True).encode()))


def archive(files):
    # Keep raw traces, reference data, environment and private evaluation files local.
    return {name:digest for name,digest in files.items() if name.endswith(".py")
            or name.startswith("configs/") or name.startswith("docs/TOOLSANDBOX_")}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--seal", action="store_true")
    args=parser.parse_args()
    files=inputs()
    release=dict(protocol_sha256=PROTOCOL,files=files,evidence=evidence())
    selected=archive(files)
    if args.seal:
        require(not LOCK.exists() and not BUNDLE.exists(), "Release already sealed")
        with ZipFile(BUNDLE,"x",compression=ZIP_DEFLATED) as z:
            for name in selected:
                z.write(ROOT/name,name)
            z.writestr("SHA256.json",json.dumps(selected,indent=2))
    with ZipFile(BUNDLE) as z:
        require(len(z.namelist())==len(selected)+1 and json.loads(z.read("SHA256.json"))==selected, "bundle")
        for name,digest in selected.items():
            require(sha(z.read(name))==digest, name)
    release["archive_sha256"]=sha(BUNDLE.read_bytes())
    if args.seal:
        with LOCK.open("x",encoding="utf-8") as f:
            json.dump(release,f,indent=2)
            f.write("\n")
    require(read(LOCK)==release, "Release drift")
    print("OK",len(files),"files,",len(selected),"archived,",release["evidence"]["count"],"episodes")


if __name__=="__main__":
    main()
