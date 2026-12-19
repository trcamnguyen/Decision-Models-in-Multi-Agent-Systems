"""Train-100 runner. Default = local checks only. A single cumulative cap covers all methods."""
import argparse
from collections import Counter
from pathlib import Path
from unittest.mock import patch
import math
import time

from dotenv import load_dotenv

import apibank_dev100 as dev
import run_apibank_restored as runner
from routerlab import decision_models
from routerlab.apibank import backend, episode, etp30, progress, validated, workflow
from routerlab.apibank.data import read, save, digest

base, pilot = runner.base, runner.pilot
OUT = base.ROOT/'dev100_progress_v1'
METHODS = progress.METHODS


def schedule(tasks, methods):
    # Rotate the order per task to spread provider changes across the methods.
    for i,uid in enumerate(sorted(tasks)):
        shift = i % len(METHODS)
        for method in METHODS[shift:]+METHODS[:shift]:
            if method in methods:
                yield uid,method


def protocol(cap):
    modules=(dev,runner,base,pilot,decision_models,backend,episode,etp30,progress,validated,workflow)
    hashes={m.__name__:digest(Path(m.__file__).read_bytes()) for m in modules}
    hashes['runner']=digest(Path(__file__).read_bytes())
    return dict(code=hashes,manifest=digest((dev.DATA/'manifest.json').read_bytes()),
                actions=episode.ACTION_LIMIT, generations=etp30.MULTI_LIMIT, per_action=etp30.PER_ACTION,
                methods=list(METHODS),router=base.MODEL,expert=pilot.EXPERT,reviewer=pilot.REVIEWER,
                max_usd=cap,floor=pilot.FLOOR)


def scores(results):
    counts=Counter()
    for r in results:
        counts['tasks']+=1
        counts.update(r['proxy'])
        counts['steps']+=len(r['steps'])
        counts['masked']+=sum(d['masked'] for d in r.get('decisions',[]))
        counts['generation_limit']+=int(r['stop']=='generation_limit')
        for e in r['events']:
            counts['usd']+=float(e.get('usd') or 0)
            counts['unknown_usage']+=int(e.get('usd') is None)
            counts['decisions' if e['kind'] in ('screen','next_action') else 'generations']+=1
            counts['reviews']+=int(e['kind']=='review')
    return dict(counts)


def collect(data, methods, cap, folder):
    tasks,banks,fixtures=data
    base.freeze(folder/'protocol.json',protocol(cap))
    if (folder/'meter.json').exists() and read(folder/'meter.json')['inflight']:
        raise RuntimeError('Check unresolved requests before resuming')
    pending=[]
    for uid,method in schedule(tasks,methods):
        path=folder/method/(uid+'.json')
        if path.exists():
            row=read(path)
            if (row['initial']!=tasks[uid]['initial'] or row['episode']!=uid or row['mode']!=method
                    or row['proxy']!=dev.summarize(row,fixtures[uid])):
                raise ValueError(path)
        else:
            pending.append((uid,method,path))
    if pending:
        load_dotenv(pilot.BASE/'.env')
        with patch.object(pilot,'OUT',folder),patch.object(pilot,'LIMIT',cap):
            meter=runner.Meter()
            for i,(uid,method,path) in enumerate(pending,1):
                client=base.Backend114(meter)
                task=tasks[uid]
                start=time.monotonic()
                try:
                    result=dev.run(task,banks.get(str(task['level']),{}),fixtures[uid],client,method)
                except Exception:
                    save(folder/'errors'/f'{uid}-{method}-{time.time_ns()}.json',client.events)
                    raise
                save(path,dict(episode=uid,mode=method,events=client.events,
                               seconds=time.monotonic()-start,**result))
                if i%10==0:
                    print(i,len(pending),round(meter.state['cost'],6),flush=True)
    for method in methods:
        paths=[folder/method/(uid+'.json') for uid in sorted(tasks)]
        base.freeze(folder/method/'locked.json',{p.stem:digest(p.read_bytes()) for p in paths})
        result=scores(read(p) for p in paths)
        save(folder/method/'summary.json',result)
        print(method,result)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--method',choices=(*METHODS,'all'),default='all')
    parser.add_argument('--run',action='store_true',help='Enable paid OpenRouter inference')
    parser.add_argument('--max-usd',type=float,help='Shared cumulative spending guard, including resumed runs')
    args=parser.parse_args()
    if args.run and not (args.max_usd and args.max_usd>0 and math.isfinite(args.max_usd)):
        parser.error('Paid mode needs a positive --max-usd')
    methods=METHODS if args.method=='all' else (args.method,)
    dev.check()
    data=dev.load()
    print('methods',methods,'tasks x methods',len(list(schedule(data[0],methods))))
    if not args.run:
        print('Offline checks only. No model requests.')
        return
    collect(data,methods,args.max_usd,OUT)


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    main()
