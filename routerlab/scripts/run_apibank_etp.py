"""Freeze the clean cohort, exercise the native tools offline, or collect unscored trajectories."""
import argparse
import csv
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor,as_completed
from pathlib import Path
from collections import defaultdict,Counter
from dotenv import load_dotenv
from routerlab.apibank.data import build,read,save,digest
from routerlab.apibank.episode import Environment,EpisodeBackend,public,run_episode,fingerprint
from routerlab.apibank.backend import balance,EXPERT,REVIEWER,JEV
from routerlab.apibank.native import native
from routerlab.apibank.validated import gold_call,cohort
from routerlab.apibank.gate import require_validation

BASE=Path(__file__).resolve().parents[1]
ROOT=BASE/'runs/apibank'
OUT=ROOT/'etp_s42_v1'
MANIFEST=BASE/'manifests/apibank_etp_s42_v1.json'
MODES=('jev','single','fixed','route_only')
LIMIT=1.0
FLOOR=0.16
RESERVE=.004
def groups():
    manifest,b=build(ROOT)
    assert manifest==read(BASE/'manifests/apibank_jev_s42.json')
    require_validation(ROOT,cohort(b,read(BASE/'configs/apibank/quarantine.json')))
    g=defaultdict(list)
    for p in b:g[p.episode].append(p)
    return g

def freeze(g):
    folder=BASE.parent/'output/apibank_ground_truth_20261218'
    def rows(file):
        with (folder/(file+'.csv')).open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
    flagged={r['episode'] for r in rows('exceptions')}
    mismatch={r['key'][:6] for r in rows('probe_review') if r['review']=='equivalent_rejected'}
    year={r['key'][:6] for r in rows('boundary_review') if r['case']=='2099'}
    entries=[]
    for ep,ps in g.items():
        i=int(ep[3:])
        reason=[]
        if ep in flagged:reason.append('ground_truth')
        if i==5:reason.append('document_fallback')
        if i in {33,53,68,96}:reason.append('unchanged_state')
        if i in {97,101,102}:reason.append('incomplete_reference')
        if 115<=i<=119:reason.append('restaurant_distance')
        if 140<=i<=144:reason.append('salary_period')
        if ep in mismatch:reason.append('equivalent_rejected')
        if ep in year:reason.append('ignored_year')
        entries.append(dict(episode=ep,level=ps[0].level,points=len(ps),excluded=reason))
    assert len(entries)==150 and sum(not x['excluded'] for x in entries)==78
    obj=dict(seed=42,source=digest((BASE/'manifests/apibank_jev_s42.json').read_bytes()),episodes=entries)
    if MANIFEST.exists():assert obj==read(MANIFEST)
    else:save(MANIFEST,obj)

def selected(g):
    m=read(MANIFEST)
    assert m['source']==digest((BASE/'manifests/apibank_jev_s42.json').read_bytes())
    return {x['episode']:g[x['episode']] for x in m['episodes'] if not x['excluded']}

def protocol():
    files=[Path(__file__),MANIFEST,BASE/'docs/APIBANK_ETP_V1_VI.md',BASE/'src/routerlab/decision_models.py']
    files.extend(BASE/('src/routerlab/apibank/'+f+'.py') for f in ('backend','data','episode','workflow','native','validated'))
    return dict(hashes={p.name:digest(p.read_bytes()) for p in files},modes=list(MODES),budget=6,
                expert=EXPERT,jev=JEV,reviewer=REVIEWER,limit=LIMIT,floor=FLOOR)

def verify(batch,catalog):
    checks={}
    for ep,ps in batch.items():
        initial=public(ps,catalog)
        assert initial['user']
        env=Environment(ps[0].level,initial)
        for p in ps:
            a=env.act(gold_call(p))
            assert a.get('exception') is None and a['output'] is not None,(p.key,a.get('exception'))
        checks[ep]=dict(public_sha=fingerprint(initial),steps=len(ps))
    assert len(checks)==78 and sum(r['steps'] for r in checks.values())==209
    proof=dict(protocol=protocol(),tasks=checks)
    if (OUT/'preflight.json').exists():assert proof==read(OUT/'preflight.json')
    else:save(OUT/'preflight.json',proof)
    print("preflight",len(checks),Counter(ps[0].level for ps in batch.values()),flush=True)


class BudgetStop(Exception):pass


class Meter:
    def __init__(self):
        self.lock=threading.Lock()
        self.local=threading.local()
        self.path=OUT/'meter.json'
        self.current=balance()
        self.state=read(self.path) if self.path.exists() else dict(initial=self.current,cost=0,requests=0,unknown=0)
        self.pending=0
        self.last=0
        self.persist()

    def persist(self):
        save(self.path,dict(self.state,latest=self.current,inflight=self.pending))

    def reserve(self):
        with self.lock:
            if time.monotonic()-self.last>25:
                self.current=balance()
                self.last=time.monotonic()
            due=(self.pending+1+self.state['unknown'])*RESERVE
            if max(self.state['cost'],self.state['initial']-self.current)+due>LIMIT or self.current-due<FLOOR:
                raise BudgetStop('spend guard')
            self.pending+=1
            self.local.n=getattr(self.local,'n',0)+1

    def finish(self,event):
        with self.lock:
            n=getattr(self.local,'n',0)
            self.local.n=0
            self.pending-=n
            self.state['requests']+=n
            amount=event.get('usd')
            self.state['unknown']+=max(0,n-int(amount is not None))
            self.state['cost']+=float(amount or 0)
            self.persist()

def collect(batch,catalog,jobs):
    proof=read(OUT/'preflight.json')
    assert proof['protocol']==protocol()
    tasks={ep:public(ps,catalog) for ep,ps in batch.items()}
    assert all(proof['tasks'][k]['public_sha']==fingerprint(v) for k,v in tasks.items())
    load_dotenv(BASE/'.env')
    meter=Meter()
    stop=threading.Event()
    def work(ep,mode):
        path=OUT/mode/(ep+'.json')
        if path.exists():
            row=read(path)
            assert row['episode']==ep and row['mode']==mode and row['initial']==tasks[ep]
            return 'prior'
        if stop.is_set():return 'skipped'
        backend=EpisodeBackend(meter)
        start=time.monotonic()
        try:
            trace=run_episode(tasks[ep],batch[ep][0].level,backend,mode)
            save(path,dict(episode=ep,mode=mode,events=backend.events,seconds=time.monotonic()-start,**trace))
            return 'ok'
        except Exception as exc:
            save(OUT/'errors'/f'{ep}-{mode}-{time.time_ns()}.json',dict(events=backend.events,error=str(exc)[:350]))
            print('error',ep,mode,type(exc).__name__,str(exc)[:140],flush=True)
            if isinstance(exc,BudgetStop):stop.set()
            return 'error'
    status=Counter()
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        futures=[pool.submit(work,ep,m) for modes in (MODES[:2],MODES[2:]) for ep in tasks for m in modes]
        for f in as_completed(futures):
            status[f.result()]+=1
            if status['error']>=8 and status['ok']==0:stop.set()
            if sum(status.values())%12==0:print(dict(status),meter.state,flush=True)
    meter.current=balance()
    meter.persist()
    print(status,meter.state,'balance',meter.current,flush=True)
    if status['error'] or status['skipped']:raise SystemExit(1)

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--run',action='store_true')
    ap.add_argument('--jobs',type=int,default=12)
    args=ap.parse_args()
    g=groups()
    if not args.run:freeze(g)
    batch=selected(g)
    with native(ROOT) as (catalog,_):
        if args.run:collect(batch,catalog,args.jobs)
        else:verify(batch,catalog)
