"""Rebuild the local review assignment and verify the published v1 and v2 files offline."""
import csv
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from routerlab.litemas_v2.analysis import blind


def main():
    plan = "reports/litemas_v2/blind_plan_private.json"
    for version in ("v1", "v2.offline"):
        lock = ROOT / f"configs/litemas/{version}.lock.json"
        files = json.loads(lock.read_bytes())["files"]
        for name, expected in files.items():
            path = ROOT / name
            if name == plan and not path.exists():
                with path.with_name("paired_inputs.csv").open(encoding="utf-8-sig", newline="") as stream:
                    selected = [row for row in csv.DictReader(stream) if row["protocol"] != "strict"]
                content = (json.dumps(blind(selected), ensure_ascii=False, indent=2) + "\n").encode()
                if sha256(content).hexdigest() != expected:
                    raise ValueError("Local review plan does not match frozen hash")
                with path.open("xb") as output:
                    output.write(content)
            if sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest() != expected:
                raise ValueError(f"Mismatch in {name}")
        print(version, len(files), "files verified")


if __name__ == "__main__":
    main()
