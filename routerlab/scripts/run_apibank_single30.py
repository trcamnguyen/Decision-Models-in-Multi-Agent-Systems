"""Single-only API-Bank 242. Isolate the environment action limit and spend ledger."""
import argparse
import csv
from pathlib import Path
from unittest.mock import patch
import run_apibank_restored as prev
from run_apibank_restored import base, cohort, episode, read, save, digest

ROOT = base.ROOT
OUT = ROOT/'etp_s42_single30_242'
OLD_REPORT = base.pilot.BASE.parent/'output/apibank_etp242'
REPORT = OLD_REPORT.parent/'apibank_single30_242'
CAP = .20

def previous():
    prev.check_protocol()
    with (OLD_REPORT/'etp_audit.csv').open(encoding='utf-8-sig') as f:
        old={r['episode']:r for r in csv.DictReader(f) if r['mode']=='single'}
    lock=read(OLD_REPORT/'locked.json')
    for ep,row in old.items():
        prior=base.OLD if row['inherited']=='True' else base.OUT if row['origin']=='original' else prev.OUT
        path=prior/'single'/(ep+'.json')
        assert digest(path.read_bytes())==row['trace_sha256']==lock['single/'+ep]
        row['path']=path
    assert len(old)==242
    return old

def prepare():
    old=previous()
    batch=cohort.cohort()
    assert set(batch)==set(old) and base.pilot.FLOOR==.16
    protocol=read(prev.OUT/('protocol_'+cohort.MANIFEST.stem+'.json'))
    for key,path in [('manifest',cohort.MANIFEST),('adapter',cohort.__file__),('service_adapter',cohort.prior.__file__),('runner',prev.__file__)]:
        assert digest(Path(path).read_bytes())==protocol[key]
    base.freeze(OUT/'protocol.json',dict(source=protocol,original=digest((OLD_REPORT/'locked.json').read_bytes()),
                  runner=digest(Path(__file__).read_bytes()),limit=CAP,model=base.pilot.EXPERT,
                  mode='single',actions=30,repeat_stop=3))
    return old,batch

def main(paid,jobs):
    old,batch=prepare()
    with cohort.environment() as catalog, patch.object(episode,'ACTION_LIMIT',30):
        tasks={ep:episode.public(ps,catalog) for ep,ps in batch.items()}
        pending=[]
        for ep,t in sorted(tasks.items()):
            assert read(old[ep]['path'])['initial']==t,ep
            path=OUT/'single'/(ep+'.json')
            if path.exists():
                row=read(path)
                assert row['initial']==t and row['episode']==ep and row['mode']=='single'
                assert row['events'][0]['state']['task']['actions_remaining']==30
            else:
                pending.append((ep,'single'))
        base.freeze(OUT/'inputs.json',{ep:episode.fingerprint(t) for ep,t in tasks.items()})
        print('Matched',len(tasks),'pending',len(pending),'limit',episode.ACTION_LIMIT,flush=True)
        if paid and pending:
            with patch.object(prev,'OUT',OUT),patch.object(base.pilot,'OUT',OUT),patch.object(base.pilot,'LIMIT',CAP):
                prev.collect(tasks,batch,pending,CAP,jobs)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--run',action='store_true')
    parser.add_argument('--jobs',type=int,default=20)
    args=parser.parse_args()
    if not __debug__:raise RuntimeError('Assertions required')
    main(args.run,args.jobs)
