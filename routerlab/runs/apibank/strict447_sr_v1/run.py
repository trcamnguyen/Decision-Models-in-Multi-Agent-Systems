"""Isolated 447-point next-call run. prepare, check, run, score are separate phases."""
import sys, json, os, time, csv, threading, collections
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import redirect_stdout
import io
HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
PAPER=Path(os.environ.get('APIBANK_PAPER_ROOT', HERE.parents[4]/'paper-apibank'/'routerlab'))
sys.path[:0]=[str(PAPER/'scripts'),str(PAPER/'src')]
import run_apibank_independent242 as ind
from routerlab.apibank import workflow as wf, progress, revision, action_edit as edit, backend, data
from routerlab.apibank.native import native
from routerlab.apibank.validated import parse
n=ind.n
read,save=data.read,data.save
CAP=.50
BUDGET=6
MAN=ROOT.parents[1]/'manifests/apibank_jev_s42.json'
def batch():
    os.environ['GIT_OPTIONAL_LOCKS']='0'
    man,points=data.build(ROOT)
    assert man==read(MAN) and len(points)==447
    assert [p.key for p in points]==read(ROOT/'reference/replay/protocol.json')['keys']
    return points
def visible(p,cat):
    x=p.public(cat)
    known={t['name']:t for t in x['tools']}
    for h in x['history']:
        if h.get('name')=='ToolSearcher' and h.get('output'):
            out=h['output']
            for t in out if isinstance(out,list) else [out]:
                if t['name'] in cat[p.level]:
                    known[t['name']]=cat[p.level][t['name']]
    x['tools']=list(known.values())
    assert 'target' not in x and all(t['name']!='Finish' for t in x['tools'])
    return x
def prepare():
    pts=batch()
    with native(ROOT) as (catalog,_):
        tasks={p.key:visible(p,catalog) for p in pts}
    save(HERE/'inputs.json',tasks)
    print('points',len(tasks),collections.Counter(k[:2] for k in tasks),'episodes',len({p.episode for p in pts}))
    print('schema counts',collections.Counter(len(t['tools']) for t in tasks.values()))
    test()
def names(s):return [t['name'] for t in s['task']['tools']]
# A point has no final-answer action. Only the next API can be submitted.
edit.names=names
edit.FORMATS['structured']=edit.FORMATS['structured'].split(' To finish,')[0]
class PointClient(n.Client):
    def __init__(self,tr):
        super().__init__(tr)
        self.reviews=0
        for c in (wf.SCREEN,wf.ROUTE):
            self.adapters[c.name].contract=c
    def decide(self,contract,state):
        ft=progress.features(state,state['remaining_generations'],self.reviews)
        return backend.Backend.decide(self,contract,dict(state,progress=ft))
    def generate(self,role,prompt,state):
        ds=state['drafts']
        if role=='review':self.reviews+=1
        if role=='review' or not ds or ds[-1].get('verdict')!='REVISE':
            return backend.Backend.generate(self,role,prompt,state)
        assert ds[-1]['author']==role
        prompt=wf.RULES+' '+wf.POOL[role]+revision.REPAIR+edit.COMMON+edit.FORMATS['structured']
        raw=backend.Backend.generate(self,role,prompt,dict(state,action_names=names(state)))
        rendered=None
        if self.events[-1]['finish']=='stop':
            try:
                _,name,args=edit.decode(state,raw,'structured')
                rendered=edit.render(name,args)
            except (ValueError,RecursionError):pass
        self.events[-1]['sr_rendered']=rendered
        return rendered or raw
class Transport(ind.Fresh):
    def __init__(self,m,u,meter):
        n.Transport.__init__(self,HERE,m,u,ind.Paid(),meter)
class Meter(n.Ledger):
    def reserve(self):
        with self.cond:
            if self.state['unknown']:raise RuntimeError('unknown billing')
        super().reserve()
    def persist(self):
        if self.state['requests']%50==0 or self.inflight==0 or self.state['unknown']:
            super().persist()
def test():
    t=next(iter(read(HERE/'inputs.json').values()))
    s={'task':t,'drafts':[dict(author='proposer',call='[Missing()]',verdict='REVISE',feedback='fix')],'remaining_generations':4}
    assert names(s)==['QueryScene']
    assert not progress.features(s,4,1)['schema_valid']
    assert edit.decode(s,'{"action_id":0,"arguments":{"name":"test"}}','structured')[1]=='QueryScene'
    tr=type('Dry',(),{'entries':[]})()
    with ind.patch.dict(os.environ,{'OPENROUTER_API_KEY':'offline-test'}):
        cl=PointClient(tr)
    assert cl.adapters['screen'].contract==wf.SCREEN
    assert 'Finish' not in edit.FORMATS['structured']
    assert set(read(HERE/'inputs.json'))==set(read(ROOT/'reference/replay/protocol.json')['keys'])
    print('offline checks passed',ind.MODELS,backend.REVIEWER,n.MODEL)
def tracepath(m,u):return HERE/'predictions'/m/(u+'.json')
def predict(m,u,t,meter):
    path=tracepath(m,u)
    assert not path.exists()
    tr=Transport(m,u,meter)
    n.TLS.fresh=tr
    client=PointClient(tr)
    start=time.monotonic()
    try:pred=wf.predict(t,client,'jev',BUDGET)
    finally:del n.TLS.fresh
    es=client.events
    assert not tr.records and len(es)==len(tr.entries)
    assert 1<=sum('raw' in e for e in es)<=BUDGET
    assert all(e['request_id'] and e['usd'] is not None for e in es)
    assert all(e['requested']==(backend.REVIEWER if e['kind']=='review' else ind.MODELS[m] if 'raw' in e else n.MODEL) for e in es)
    assert all('progress' in e['state'] for e in es if 'raw' not in e)
    save(path,dict(key=u,model=m,events=es,prediction=pred,seconds=time.monotonic()-start))
def run():
    test()
    inputs=read(HERE/'inputs.json')
    spec=dict(inputs=data.digest((HERE/'inputs.json').read_bytes()),script=data.digest(Path(__file__).read_bytes()),
        cap=CAP,models=ind.MODELS,reviewer=backend.REVIEWER,router=n.MODEL,limit=BUDGET)
    file=HERE/'spec.json'
    if file.exists():assert read(file)==spec
    else:save(file,spec)
    n.load_dotenv(ROOT.parents[2]/'.env')
    assert os.getenv('OPENROUTER_API_KEY')
    meter=Meter(HERE,CAP)
    print('balance',round(meter.current,5),'cap',CAP)
    if meter.current<.16+CAP-meter.state['cost']:raise RuntimeError('insufficient reserve')
    for m in ('qwen','ministral'):
        left=[u for u in inputs if not tracepath(m,u).exists()]
        if not left:continue
        print('starting',m,len(left))
        with ind.backbone(m):
            predict(m,left[0],inputs[left[0]],meter)
            with ThreadPoolExecutor(max_workers=12) as pool:
                pending=[pool.submit(predict,m,u,inputs[u],meter) for u in left[1:]]
                try:
                    for f in as_completed(pending):f.result()
                except BaseException:
                    for f in pending:f.cancel()
                    raise
        print('complete',m,meter.state['cost'])
    meter.current=n.balance()
    meter.persist()
    print('finished',meter.state,'balance',meter.current)
def score():
    pts=batch()
    tasks=read(HERE/'inputs.json')
    results=[]; ids=set()
    with native(ROOT) as (cat,judge):
        assert tasks=={p.key:visible(p,cat) for p in pts}
        for m in ind.MODELS:
            summary=collections.Counter()
            rows=[]
            for p in pts:
                u=p.key
                trace=read(tracepath(m,u))
                assert (trace['key'],trace['model'])==(u,m)
                es=trace['events']
                log=[json.loads(s)['response']['id'] for s in (HERE/'journals'/m/(u+'.jsonl')).read_bytes().splitlines()]
                assert log==[e['request_id'] for e in es] and not ids.intersection(log) and len(set(log))==len(log)
                ids.update(log)
                call=trace['prediction']['call']
                with redirect_stdout(io.StringIO()):
                    result=judge(p,call)
                rows.append(dict(model=m,key=u,level=p.level,api=p.target['api_name'],correct=int(result['correct']),
                    reason=result['reason'],usd=sum(e['usd'] for e in es),requests=len(es),seconds=trace['seconds'],
                    repairs=sum('sr_rendered' in e for e in es),reviews=sum(e['kind']=='review' for e in es)))
                summary[result['reason']]+=1
            print(m,summary,'usd',sum(r['usd'] for r in rows),'repairs',sum(r['repairs'] for r in rows))
            for l in (1,2,3,None):
                v=[r for r in rows if l is None or r['level']==l]
                print(l,sum(r['correct'] for r in v),len(v))
            results.extend(rows)
    assert len(results)==894
    with (HERE/'scores.csv').open('w',encoding='utf-8-sig',newline='') as out:
        w=csv.DictWriter(out,fieldnames=list(results[0]));w.writeheader();w.writerows(results)
    print('Unique response IDs',len(ids),'Total recorded billing',sum(r['usd'] for r in results))
if __name__=='__main__':
    assert __debug__
    {'prepare':prepare,'run':run,'score':score,'test':test}[sys.argv[1]]()
