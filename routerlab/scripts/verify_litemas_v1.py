"""Offline freeze check. --seal exclusively creates a new lock, never updates an existing one."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from routerlab.litemas.frozen import LOCK, ROOT, Mode, prepare, snapshot, verify


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seal",action="store_true")
    parser.add_argument("--benchmark",choices=("apibank","toolsandbox","tau2"),
                        help="Load all three bound entry points in this benchmark's Python environment")
    args = parser.parse_args()
    if args.seal:
        data = snapshot()
        with (ROOT/LOCK).open("x",encoding="utf8",newline="\n") as f:
            f.write(json.dumps(data,indent=2)+"\n")
    result = verify()
    print(result["version"],len(result["files"]),"files verified")
    if args.benchmark:
        for mode in Mode:
            prepare(args.benchmark,mode)
            print(args.benchmark,mode.value,"loaded")


if __name__=="__main__":
    main()
