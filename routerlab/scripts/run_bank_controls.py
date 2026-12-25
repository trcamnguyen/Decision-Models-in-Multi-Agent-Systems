"""Offline by default. The single live writer requires an explicit cumulative cap."""
import argparse
import math
import os
from pathlib import Path
import subprocess

import bank_controls as b

UPSTREAM = 'be0603bc29f4656a1c301c2a5d78dc6f1d7a5bd4'


def preflight(stage):
    b.check()
    files = ['scripts/'+name+'.py' for name in (
        'run_bank_controls','bank_controls','collect_bank_series','run_apibank_core_deepseek',
        'apibank_dev100','apibank_etp242','fit_apibank_skill')]
    prepared = None
    if stage in ('skill','magentic'):
        import apibank_etp242 as cohort
        if len(cohort.cohort())!=242:
            raise ValueError('Wrong test inventory')
    if stage!='magentic':
        import skillorchestra
        import bank_skill_learning as learn
        source = Path(skillorchestra.__file__).resolve().parent
        commit = subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD'],text=True).strip()
        if commit!=UPSTREAM:
            raise ValueError('Unexpected SkillOrchestra checkout')
        files += ['scripts/bank_skill_control.py','scripts/bank_skill_learning.py']
        prepared = b.dev.load()
        fit,_ = learn.split(prepared[0])
        if stage=='learn':
            learn.bundles(prepared,fit)
        if stage=='select':
            print('Candidates', [c.name for c in learn.candidates(learn.load_book('learn',prepared))])
        if stage=='skill':
            learn.load_book('select',prepared)
    protocol = dict(config=b.CONFIG, upstream=None if stage=='magentic' else UPSTREAM,
                    files={name:b.data.digest((b.ROOT/name).read_bytes()) for name in files})
    if stage!='magentic':
        protocol['package'] = {p.relative_to(source).as_posix():learn.fingerprint(p)
                               for p in sorted(source.rglob('*.py'))}
    return prepared, protocol


def bind(name, protocol):
    path = b.OUT/(name+'.json')
    if path.exists():
        if b.data.read(path)!=protocol:
            raise ValueError('Protocol changed: '+name)
    else:
        b.data.save(path,protocol)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stage',choices=['magentic','explore','learn','select','skill'],required=True)
    parser.add_argument('--run',action='store_true')
    parser.add_argument('--max-usd',type=float)
    args = parser.parse_args()
    stage = args.stage
    if args.run and (not args.max_usd or not math.isfinite(args.max_usd) or args.max_usd<=0 or not __debug__):
        parser.error('Explicit positive cumulative USD cap and normal Python mode required')
    prepared,protocol = preflight(stage)
    print('Checked',stage,b.MODEL,b.WORKER,'ETP-242' if stage in ('magentic','skill') else 'fit80/val20')
    if not args.run:
        print('Offline only. No inference.')
        return
    b.OUT.mkdir(exist_ok=True,parents=True)
    with (b.OUT/'writer.lock').open('a+b') as guard:
        guard.seek(0)
        if os.name=='nt':
            import msvcrt
            msvcrt.locking(guard.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
        bind('magentic_protocol' if stage=='magentic' else 'skill_protocol',protocol)
        if stage=='magentic':
            b.test_set(b.MAG,b.sender(args.max_usd))
            return
        import bank_skill_learning as learn
        if stage=='skill':
            book = learn.load_book('select',prepared)
            bind('test_policy',dict(selection=learn.fingerprint(b.OUT/'select/locked.json')))
            b.test_set(b.SKILL,b.sender(args.max_usd),learn.policy.run_skill,book=book)
        elif stage=='explore':
            learn.policy.explore(prepared,learn.split(prepared[0])[0],b.sender(args.max_usd))
        elif stage=='learn':
            if (b.OUT/'learn').exists():
                raise ValueError('Learning output exists. Inspect before any additional spend.')
            learn.fit_book(prepared,b.sender(args.max_usd))
        else:
            learn.select(prepared,b.sender(args.max_usd))


if __name__=='__main__':
    main()
