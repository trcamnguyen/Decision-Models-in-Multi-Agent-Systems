"""Single Windows coordinator across collection, infrastructure repair and offline scoring."""
import argparse
import os
import msvcrt
import time
from collections import Counter
from pathlib import Path
import collect_bank_series as b
import resume_bank_series as repair
import audit_bank_series as audit

def remaining(items):
    return [b.folder(x) for x in items if not (b.folder(x)/'locked.json').exists()
            and not (b.folder(x)/'recovered/locked.json').exists()]

def main():
    args=argparse.ArgumentParser()
    args.add_argument('--run',action='store_true',required=True)
    args.parse_args()
    with (b.OUT/'coordinator.lock').open('a+b') as lock:
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        items=b.queue()
        print('coordinator',os.getpid(),flush=True)
        b.main(True)
        for i in range(3):
            missing=remaining(items)
            if not missing or any(not (d/'attempt.json').exists() for d in missing):
                break
            if i:
                time.sleep(60)
            repair.main(True)
            if len(remaining(items))>=len(missing):
                break
        print('unsealed',len(remaining(items)),flush=True)
        for p in ('strict','etp'):
            audit.main(p)
        print('complete',flush=True)

if __name__=='__main__':
    main()
