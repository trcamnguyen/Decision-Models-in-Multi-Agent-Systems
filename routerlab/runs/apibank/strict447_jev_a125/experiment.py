"""Strict-447 with Jev 1.14. Run via the API-Bank venv. Offline unless --run."""
import sys, os, time, json, math, csv, threading, io, importlib.util
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from collections import Counter
import requests
OUT=Path(__file__).resolve().parent
DATA=OUT.parent
ROOT=DATA.parents[1]
sys.path[:0]=[str(ROOT/'src'),str(ROOT/'scripts')]
import run_apibank_jev_sr242 as jev
spec=importlib.util.spec_from_file_location('strict_sr',DATA/'strict447_sr_v1/run.py')
s=importlib.util.module_from_spec(spec)
spec.loader.exec_module(s)
backend,wf,read,save=s.backend,s.wf,s.read,s.save
assert __debug__ and s.ROOT==DATA and jev.backend==backend and jev.paper.sr.edit is s.edit
jev.OUT=OUT
jev.CAP=.80
assert jev.FLOOR==.16 and jev.RESERVE==.004
arms={'A1':jev.REVIEW,'A2':jev.EXPERT,'A5':jev.EXPERT}
inputs=read(s.HERE/'inputs.json')
h=s.data.digest((s.HERE/'inputs.json').read_bytes())
assert h==read(DATA/'strict447_controls_v1/spec.json')['inputs']
assert len(inputs)==447 and len({u.rsplit('-',1)[0] for u in inputs})==150
assert set(inputs)==set(read(DATA/'reference/replay/protocol.json')['keys'])
assert all('target' not in t and all(x['name']!='Finish' for x in t['tools']) for t in inputs.values())
assert jev.ROUTER=='typesafe/jev-1.14'
TLS=jev.TLS
def output(arm,u):return OUT/'predictions'/arm/(u+'.json')
class Point(jev.Client):
    def __init__(self,arm,u,meter):
        self.arm=arm
        self.reviews=0
        super().__init__(arm+'/'+u,meter)
        for c in (wf.SCREEN,wf.ROUTE):
            self.adapters[c.name].contract=c
    def decide(self,contract,state):
        if self.arm=='A5':return s.PointClient.decide(self,contract,state)
        return backend.Backend.decide(self,contract,state)
    def generate(self,role,prompt,state):
        if self.arm=='A5':return s.PointClient.generate(self,role,prompt,state)
        return backend.Backend.generate(self,role,prompt,state)
class Meter(jev.Ledger):
    def reserve(self):
        with self.lock:
            if self.data['unknown']>=4:raise RuntimeError('unresolved charge guard')
            super().reserve()
def run_one(arm,u,meter):
    if not hasattr(TLS,'http'):TLS.http=requests.Session()
    if output(arm,u).exists():return
    t0=time.monotonic()
    c=TLS.client=Point(arm,u,meter)
    pred=wf.predict(inputs[u],c,'jev',6)
    assert c.pos==len(c.events) and c.pos>=len(c.prior)
    result=dict(arm=arm,key=u,events=c.events,prediction=pred,seconds=time.monotonic()-t0)
    verify(result,arm,u)
    save(output(arm,u),result)
def verify(t,arm,u):
    assert t['arm']==arm and t['key']==u
    generations=0
    for e in t['events']:
        st=e['state']
        assert st['task']==inputs[u] and st['remaining_generations']==6-generations
        assert e['request_id'] and e['usd'] is not None
        if e['kind'] in ('screen','next_action'):
            assert e['model']==jev.ROUTER or e['model'].startswith(jev.ROUTER+'-20')
            assert ('progress' in st)==(arm=='A5')
        else:
            generations+=1
            assert 'progress' not in st and e['model']==(jev.REVIEW if e['kind']=='review' else arms[arm])
            if e['kind']=='review':assert e['prompt']==wf.REVIEW
            else:
                repair=arm=='A5' and st['drafts'] and st['drafts'][-1].get('verdict')=='REVISE'
                assert bool(repair)==('sr_rendered' in e)
                if not repair:assert e['prompt']==wf.RULES+' '+wf.POOL[e['kind']]+wf.FORMAT
    assert 1<=generations<=6
def run():
    assert jev.load_dotenv(ROOT/'.env') or os.getenv('OPENROUTER_API_KEY')
    protocol=dict(input_sha256=h,models=arms,router=jev.ROUTER,review=jev.REVIEW,limit=6,cap=jev.CAP,
                  reserve=jev.FLOOR,qwen=jev.paper.sr.QWEN,deepseek=jev.paper.sr.REVIEW,
                  sources={str(p.name):s.data.digest(p.read_bytes()) for p in
                  [Path(__file__),Path(jev.__file__),Path(s.__file__),Path(wf.__file__),Path(s.progress.__file__),Path(s.edit.__file__)]})
    if (OUT/'protocol.json').exists():assert read(OUT/'protocol.json')==protocol
    else:save(OUT/'protocol.json',protocol)
    meter=Meter()
    print('available',round(meter.balance,6),'ledger',meter.data,flush=True)
    assert meter.balance>=jev.FLOOR+jev.CAP-meter.data['cost']
    stop=threading.Event()
    for arm in ['A5','A2','A1']:
        (OUT/'journals'/arm).mkdir(exist_ok=True,parents=True)
        todo=[u for u in inputs if not output(arm,u).exists()]
        if not todo:continue
        print(arm,'remaining',len(todo),flush=True)
        def work(uid):
            if stop.is_set():return False
            try:run_one(arm,uid,meter)
            except Exception as e:
                print('failure',arm,uid,type(e).__name__,str(e)[:85],flush=True)
                if not str(e).startswith('Transient'):stop.set()
                return False
            return True
        with patch.object(backend,'EXPERT',arms[arm]),patch.object(backend,'post_json',lambda *args:TLS.client.transport(*args)):
            run_one(arm,todo.pop(0),meter)
            done=447-len(todo)
            print(arm,done,'verified',meter.data,flush=True)
            with ThreadPoolExecutor(max_workers=24) as pool:
                fs=[pool.submit(work,u) for u in todo]
                for f in as_completed(fs):
                    if f.result():
                        done+=1
                        if done%50==0 or done==447:print(arm,done,meter.data,flush=True)
        if stop.is_set():raise SystemExit('stopped')
    meter.balance=backend.balance()
    meter.persist()
    print('final',meter.data,round(meter.balance,7),flush=True)
def score():
    pts=s.batch()
    rows=[];seen=set()
    with s.native(DATA) as (cat,judge):
        assert inputs=={p.key:s.visible(p,cat) for p in pts}
        for arm in arms:
            if not all(output(arm,p.key).exists() for p in pts):continue
            for p in pts:
                u=p.key;t=read(output(arm,u));verify(t,arm,u)
                ids=[e['request_id'] for e in t['events']]
                journal=[json.loads(l)['response'] for l in (OUT/'journals'/arm/(u+'.jsonl')).read_bytes().splitlines()]
                assert ids==[a['id'] for a in journal] and not seen.intersection(ids) and len(set(ids))==len(ids)
                seen.update(ids)
                call=t['prediction']['call']
                with redirect_stdout(io.StringIO()):v=judge(p,call)
                rows.append(dict(arm=arm,key=u,level=p.level,api=p.target['api_name'],correct=int(v['correct']),
                         reason=v['reason'],usd=sum(e['usd'] for e in t['events']),requests=len(ids),
                         trace_sha256=s.data.digest(output(arm,u).read_bytes())))
    assert rows
    stats=[]
    for arm in arms:
        r=[x for x in rows if x['arm']==arm]
        if not r:continue
        assert len(r)==447 and set(inputs)=={x['key'] for x in r}
        correct=sum(x['correct'] for x in r)
        stats.append(dict(arm=arm,n=len(r),correct=correct,accuracy_pct=round(100*correct/447,5),
            L1=sum(x['correct'] for x in r if x['level']==1),L2=sum(x['correct'] for x in r if x['level']==2),
            L3=sum(x['correct'] for x in r if x['level']==3),usd=sum(x['usd'] for x in r)))
    print(stats,len(seen))
    for name,data in [('scores',rows),('summary',stats)]:
        with (OUT/(name+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.DictWriter(f,fieldnames=list(data[0]));w.writeheader();w.writerows(data)
if __name__=='__main__':
    if sys.argv[1:] == ['--run']:run()
    elif sys.argv[1:] == ['--score']:score()
    else:
        s.test()
        with patch.dict(os.environ,{'OPENROUTER_API_KEY':'offline'}):
            for arm in arms:
                c=Point(arm,next(iter(inputs)),type('Dry',(),{'reserve':None})())
                assert c.adapters['screen'].contract==wf.SCREEN
        print('verified',len(inputs),h,arms)
