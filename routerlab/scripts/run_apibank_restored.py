"""New ETP inputs only. The original B30 protocol, ledger and traces remain frozen."""
import argparse
import csv
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from dotenv import load_dotenv
import run_apibank_b30 as base
import apibank_etp242 as cohort
from routerlab.apibank import episode, etp30
from routerlab.apibank.data import read, save, digest

OUT=base.ROOT/'etp_s42_b30_jev114_restored'
OLD=base.OUT
MODES=base.MODES
pilot=base.pilot

def original():
    with (OLD/'audit/etp_audit.csv').open(encoding='utf-8-sig') as f:
        rows=list(csv.DictReader(f))
    locked=read(OLD/'audit/locked.json')
    assert len(rows)==len(locked)==656
    for row in rows:
        key=row['mode']+'/'+row['episode']
        path=(base.OLD if row['inherited']=='True' else OLD)/(key+'.json')
        assert locked[key]==digest(path.read_bytes()) and row['id']==locked[key][:12]
    assert {(r['episode'],r['mode']) for r in rows}=={(r['episode'],m) for r in rows for m in MODES}
    return rows

def check_protocol():
    protocol=read(OLD/'protocol.json')
    assert pilot.protocol()==protocol['pilot'] and base.MODEL==protocol['router']
    assert digest(Path(etp30.__file__).read_bytes())==protocol['policy']
    assert digest(Path(base.__file__).read_bytes())==protocol['runner']
    assert episode.ACTION_LIMIT==10 and etp30.MULTI_LIMIT==30

class Meter(pilot.Meter):
    def reserve(self):
        # Wait for other workers to settle their reservations near the cap.
        while True:
            try:
                return super().reserve()
            except pilot.BudgetStop:
                with self.lock:
                    if not self.pending or getattr(self.local,'n',0):
                        raise
                time.sleep(.2)

    def persist(self):
        # A transient Windows file sharing violation must not discard a response.
        for attempt in range(10):
            try:
                return super().persist()
            except PermissionError:
                if attempt==9:raise
                time.sleep(.06)

def collect(tasks,batch,queue,limit,jobs):
    assert 0<limit<=0.50 and jobs>0
    load_dotenv(pilot.BASE/'.env')
    pilot.OUT=OUT
    pilot.LIMIT=limit
    base.freeze(OUT/'guard.json',dict(cap=limit,floor=pilot.FLOOR))
    if (OUT/'meter.json').exists():
        assert read(OUT/'meter.json')['inflight']==0
    meter=Meter()
    print('Balance',meter.current,'cap',limit,'floor',pilot.FLOOR,flush=True)
    stop=threading.Event()
    def work(pair):
        ep,mode=pair
        if stop.is_set():return 'skipped'
        backend=base.Backend114(meter)
        start=time.monotonic()
        try:
            result=etp30.run_episode(tasks[ep],batch[ep][0].level,backend,mode)
            row=dict(episode=ep,mode=mode,events=backend.events,seconds=time.monotonic()-start,**result)
            save(OUT/mode/(ep+'.json'),row)
            return 'ok'
        except Exception as exc:
            save(OUT/'errors'/f'{ep}-{mode}-{time.time_ns()}.json',
                 dict(error=str(exc)[:350],events=backend.events))
            print('interrupted',ep,mode,type(exc).__name__,str(exc)[:100],flush=True)
            if isinstance(exc,pilot.BudgetStop):stop.set()
            return 'error'
    counters=Counter()
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        futures=[pool.submit(work,p) for p in queue]
        for f in as_completed(futures):
            counters[f.result()]+=1
            if counters['error']>=max(8,counters['ok']//4):stop.set()
            if sum(counters.values())%20==0:print(counters,round(meter.state['cost'],6),flush=True)
    meter.current=base.balance()
    meter.persist()
    print(counters,read(OUT/'meter.json'),flush=True)
    if counters['ok']!=len(queue):raise SystemExit(1)

def main(args):
    check_protocol()
    prior={r['episode'] for r in original()}
    batch=cohort.cohort()
    metadata=read(cohort.MANIFEST)
    assert prior=={k for k,r in metadata.items() if r['origin']=='original'}
    assert len(batch)==242 and len(set(batch)-prior)==78
    todo={ep:ps for ep,ps in batch.items() if ep not in prior and
          (args.scope=='all' or (metadata[ep]['origin']=='online')==(args.scope=='online'))}
    with cohort.environment() as catalog:
        tasks={ep:episode.public(ps,catalog) for ep,ps in batch.items()}
        frozen={**read(OLD/'pilot_inputs.json'),**read(OLD/'extension_inputs.json')}
        assert set(frozen)==prior and all(episode.fingerprint(tasks[k])==v['public_sha'] for k,v in frozen.items())
        assert all(t['user'] and t['tools'] for t in tasks.values())
        queue=[]
        for ep in sorted(todo):
            base.freeze(OUT/'inputs'/(ep+'.json'),dict(meta=metadata[ep],public_sha=episode.fingerprint(tasks[ep])))
            for mode in MODES:
                path=OUT/mode/(ep+'.json')
                if path.exists():
                    row=read(path)
                    assert row['episode']==ep and row['mode']==mode and row['initial']==tasks[ep]
                else:
                    queue.append((ep,mode))
        print('Original',len(prior),'selected',len(todo),'pending runs',len(queue),flush=True)
        if args.run and queue:
            protocol=dict(base=digest((OLD/'protocol.json').read_bytes()),adapter=digest(Path(cohort.__file__).read_bytes()),
                          service_adapter=digest(Path(cohort.prior.__file__).read_bytes()),
                          manifest=digest(cohort.MANIFEST.read_bytes()),runner=digest(Path(__file__).read_bytes()))
            base.freeze(OUT/('protocol_'+cohort.MANIFEST.stem+'.json'),protocol)
            collect(tasks,todo,queue,args.limit,args.jobs)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--scope',choices=('online','offline','all'),default='all')
    parser.add_argument('--jobs',default=24,type=int)
    parser.add_argument('--limit',type=float,default=0)
    parser.add_argument('--run',action='store_true')
    if not __debug__:raise RuntimeError('Python assertions required')
    main(parser.parse_args())
