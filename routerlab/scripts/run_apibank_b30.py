"""Collect locked pilot inputs and audited extensions with a shared spend guard."""
import argparse, concurrent.futures, threading, time, json
from collections import Counter
from pathlib import Path
from dotenv import load_dotenv
import run_apibank_etp as pilot
from routerlab.apibank import episode, etp30
from routerlab.apibank.data import read, save, digest, points
from routerlab.apibank.native import native
from routerlab.apibank.backend import balance
from routerlab.config import DecisionModelConfig
from routerlab.decision_models import build_decision_adapter

ROOT=pilot.ROOT
OLD=ROOT/'etp_s42_v1'
OUT=ROOT/'etp_s42_b30_jev114'
MODEL="typesafe/jev-1.14"
LIMIT=1.20
MODES=("single","fixed","route_only","jev")

class Backend114(episode.EpisodeBackend):
    def __init__(self,meter):
        super().__init__(meter)
        config=DecisionModelConfig(name="jev",provider="openrouter",checkpoint=MODEL,
                                   context_limit=32768,timeout_seconds=45)
        self.adapters={c.name:build_decision_adapter(config,contract=c)[1]
                       for c in (episode.SCREEN,episode.ROUTE)}

def freeze(path,obj):
    if path.exists():
        assert read(path)==obj, path
    else:
        save(path,obj)

def cohort(part):
    proof=read(OLD/'preflight.json')
    assert pilot.protocol()==proof['protocol']
    if part=='pilot':
        batch=pilot.selected(pilot.groups())
        assert set(batch)==set(proof['tasks'])
        locked=read(OLD/'audit/locked.json')
        for ep in batch:
            for m in MODES[:2]:
                assert digest((OLD/m/(ep+'.json')).read_bytes())==locked[m+'/'+ep]
        return batch,proof['tasks']
    extension=read(OUT/'extension.json')
    batch={}
    samples=ROOT/'upstream/api-bank/lv1-lv2-samples'
    for ep,meta in extension.items():
        src=samples/meta['source']
        assert src.resolve().is_relative_to(samples.resolve())
        assert digest(src.read_bytes())==meta['sha256']
        batch[ep]=list(points(ep,int(ep[1]),[json.loads(s) for s in src.read_text(encoding='utf8').splitlines()]))
    assert not set(batch).intersection(proof['tasks'])
    return batch,extension

def run(part,jobs,paid):
    batch,proof=cohort(part)
    protocol=dict(pilot=pilot.protocol(),router=MODEL,cap=LIMIT,actions=episode.ACTION_LIMIT,
                  generations=etp30.MULTI_LIMIT,per_action=etp30.PER_ACTION,
                  policy=digest(Path(etp30.__file__).read_bytes()),runner=digest(Path(__file__).read_bytes()))
    freeze(OUT/'protocol.json',protocol)
    with native(ROOT) as (catalog,_):
        tasks={ep:episode.public(ps,catalog) for ep,ps in batch.items()}
        assert all(episode.fingerprint(t)==proof[ep]['public_sha'] for ep,t in tasks.items())
        freeze(OUT/(part+'_inputs.json'),proof)
        modes=MODES[2:] if part=='pilot' else MODES
        queue=[]
        for ep,t in tasks.items():
            for mode in modes:
                path=OUT/mode/(ep+'.json')
                if path.exists():
                    row=read(path)
                    assert row['initial']==t and row['mode']==mode and row['episode']==ep
                else:
                    queue.append((ep,mode,path))
        print(part,len(batch),'pending',len(queue),flush=True)
        if not paid or not queue:return
        load_dotenv(pilot.BASE/'.env')
        # Meter reads these globals at runtime. Use a separate ledger from the pilot.
        pilot.OUT=OUT
        pilot.LIMIT=LIMIT
        ledger=OUT/'meter.json'
        if ledger.exists():
            assert read(ledger)['inflight']==0
        meter=pilot.Meter()
        print('balance',meter.current,flush=True)
        stop=threading.Event()
        def work(ep,mode,path):
            if stop.is_set():return 'skipped'
            backend=Backend114(meter)
            start=time.monotonic()
            try:
                result=etp30.run_episode(tasks[ep],batch[ep][0].level,backend,mode)
                save(path,dict(episode=ep,mode=mode,events=backend.events,seconds=time.monotonic()-start,**result))
                return 'ok'
            except Exception as exc:
                save(OUT/'errors'/f'{ep}-{mode}-{time.time_ns()}.json',
                     dict(error=str(exc)[:350],events=backend.events))
                print('error',ep,mode,type(exc).__name__,str(exc)[:100],flush=True)
                if isinstance(exc,pilot.BudgetStop):stop.set()
                return 'error'
        status=Counter()
        with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
            futures=[pool.submit(work,*item) for item in queue]
            for f in concurrent.futures.as_completed(futures):
                status[f.result()]+=1
                if status['error']>=max(8,status['ok']//4):stop.set()
                if sum(status.values())%20==0:print(dict(status),meter.state['cost'],flush=True)
        meter.current=balance()
        meter.persist()
        print(status,meter.state,meter.current,flush=True)
        if status['ok']!=len(queue):raise SystemExit(1)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('part',choices=['pilot','extension'])
    parser.add_argument('--jobs',type=int,default=28)
    parser.add_argument('--run',action='store_true')
    args=parser.parse_args()
    if not __debug__:raise RuntimeError('Checks disabled')
    run(args.part,args.jobs,args.run)
