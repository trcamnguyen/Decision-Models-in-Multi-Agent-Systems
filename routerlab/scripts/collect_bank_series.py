"""One authorized main series. Run from routerlab. Offline unless --run."""
import argparse, hashlib, json, math, multiprocessing as mp, os, threading, time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from unittest.mock import patch
import requests
from dotenv import load_dotenv
import apibank_etp242 as cohort
import run_apibank_core_deepseek as core
from routerlab.apibank import episode, backend, data, structured_regeneration as sr
from routerlab.litemas import frozen
from routerlab.litemas_v2 import SPEC, ROOT
from routerlab.litemas_v2.systems import unit
from routerlab.litemas_v2.transport import Temporary

BASE=ROOT/'runs/apibank'
OUT=BASE/'v2_remaining'
LOCK=ROOT/'configs/litemas/v2.offline.lock.json'
LIMIT=13.20
FLOOR=.16
ARMS={'strict':{('M2','nemotron'),('M2','gemini'),('M2','deepseek'),('M4','gemini'),('M4','deepseek')}}
ARMS['etp']=ARMS['strict']|{('Random',''),('M1','nemotron'),('M1','gemini'),('M1','deepseek'),('M3','jev')}

def queue():
    assert __debug__
    frozen.verify()
    for k,v in data.read(LOCK)['files'].items():
        assert data.digest((ROOT/k).read_bytes().replace(b'\r\n',b'\n'))==v,k
    old=data.read(ROOT/'runs/litemas_v2/quality.json')
    items=[x for p in ('strict','etp') for x in old if x['benchmark']==p and (x['method'],x['router']) in ARMS[p]]
    assert len(items)==len({folder(x) for x in items})==4655
    assert all(x['seed']==42 and x['phase']=='main' for x in items)
    return items

def folder(x):
    return OUT/x['benchmark']/(x['method']+'_'+(x['router'] or 'seed42'))/x['task']

def worker(conn,out):
    global OUT
    OUT=out
    # Each worker has a private module table. The parent hosts native tools and billing.
    def rpc(*args):
        conn.send(args)
        kind,v,cost=conn.recv()
        if kind=='ok':
            return v
        exc=(Temporary if kind=='retry' else RuntimeError)(v)
        exc.billed=cost
        raise exc
    def send(url,body,headers,timeout):
        payloads.append(data.digest(json.dumps([url,body],sort_keys=True,ensure_ascii=False).encode()))
        return rpc('send',url,body,timeout)
    class Env:
        def __init__(self,level,initial):
            self.answer=None
            rpc('init',level,initial)
        def act(self,text):
            value,self.answer=rpc('act',text)
            actions.append(value)
            return value
        def view(self):
            return rpc('view')
    os.environ['OPENROUTER_API_KEY']='local-transport'
    from routerlab.litemas_v2 import systems
    class Journal(systems.Wire):
        def __call__(self,*args,**kwargs):
            response=super().__call__(*args,**kwargs)
            ledger=asdict(self.ledger)
            ledger.update(end=time.monotonic(),failed=True)
            data.save(dest/'partial.json',dict(ledger=ledger,responses=self.responses,
                      actions=actions,payloads=payloads,exception=['RuntimeError','Infrastructure failure','Interrupted']))
            return response
    systems.Wire=Journal
    with patch.object(episode,'Environment',Env):
        while (work:=conn.recv()) is not None:
            ctx,task=work
            actions,payloads=[],[]
            dest=folder(ctx)
            dest.mkdir(exist_ok=True,parents=True)
            assert not any(dest.glob('*.json'))
            try:
                trace,ledger,responses=unit(ctx,task,send)
            except Exception as e:
                info=[type(e).__name__,str(e)[:120],str(e.__cause__)[:120]]
                if hasattr(e,'ledger'):
                    data.save(dest/'attempt.json',dict(ledger=asdict(e.ledger),responses=e.responses,exception=info,
                                                     actions=actions,payloads=payloads))
                conn.send(('failure',info))
                continue
            data.save(dest/'attempt.json',dict(ledger=asdict(ledger),responses=responses))
            data.save(dest/'trace.json',trace)
            data.save(dest/'locked.json',{k:data.digest((dest/k).read_bytes()) for k in ('trace.json','attempt.json')})
            conn.send(('done',len(ledger.attempts)))

class Budget(core.Ledger):
    def reserve(self):
        with self.lock:
            d=self.data
            while True:
                if time.monotonic()-self.last>25:
                    self.balance=backend.balance()
                    self.last=time.monotonic()
                    d['since_check']=0.
                due=(1+d['pending'])*core.RESERVE
                if (d['cost']+d['unknown']*core.RESERVE+due<=LIMIT and
                    self.balance-d.get('since_check',0.)-due>=FLOOR):
                    break
                if not d['pending']:
                    raise RuntimeError('budget guard')
                self.lock.wait(1)
            d['pending']+=1
            d['attempts']+=1
            self.persist()

    def settle(self,amount):
        with self.lock:
            self.data['since_check']=self.data.get('since_check',0.)+(core.RESERVE if amount is None else amount)
            super().settle(amount)

def request(session,meter,url,body,timeout):
    model=body['model']
    assert (url==SPEC['routers']['deepseek'][1] and model in (backend.EXPERT,backend.REVIEWER)) or (
        (model,url) in [tuple(v[:2]) for v in SPEC['routers'].values()] and 'questions' in body)
    meter.reserve()
    cost=None
    try:
        response=session.post(url,json=body,headers=backend.headers(),timeout=timeout,allow_redirects=False)
        code=response.status_code
        if code==200:
            raw=response.json()
            if 'error' not in raw:
                u=raw.get('usage') or {}
                c=float(u.get('cost',u.get('cost_usd',-1)))
                if not math.isfinite(c) or c<0:
                    return 'stop','missing bill '+model,None
                cost=c
                return 'ok',raw,cost
            code=int(raw['error'].get('code',500))
        if code in (400,401,402,403,404,405,422,429):
            cost=0.
        detail=''
        if code==400:
            try:
                message=str(response.json()['error']['message'])
                detail=' '+next((w for w in ('context','safety','invalid','provider','rate limit','moderation','token')
                                 if w in message.lower()),'other')
            except Exception:
                pass
        return ('retry' if code in (408,425,429,500,502,503,504,520,522,524,529) else 'stop',
                f'HTTP {code} {model}'+detail,cost)
    except (requests.RequestException,ValueError) as e:
        return 'retry',type(e).__name__+' '+model,None
    finally:
        meter.settle(cost)

def offline(url,body,timeout):
    model=body['model']
    raw=dict(id='fixture',model=model,provider='PrimeIntellect',usage={'cost':0,'prompt_tokens':1,'completion_tokens':1})
    if 'questions' in body:
        key,q=next(iter(body['questions'].items()))
        options=q['criteria']
        choice=next(iter(options))
        raw['answers']={key:dict(choice=choice,answer=choice)}
    else:
        schema=body.get('response_format',{}).get('json_schema')
        msg='[Finish(answer="test")]'
        if schema:
            msg=json.dumps(dict(action=schema['schema']['properties']['action']['enum'][0]))
        raw['choices']=[dict(message=dict(content=msg),finish_reason='stop')]
    return 'ok',raw,0.

def main(paid):
    global OUT
    if not paid:
        OUT=BASE/('offline_series_'+str(os.getpid()))
    items=queue()
    manifest,points=data.build(BASE)
    assert manifest==data.read(ROOT/'manifests/apibank_jev_s42.json')
    batch=cohort.cohort()
    if not paid:
        selected={}
        for x in items:
            selected.setdefault((x['benchmark'],x['method'],x['router']),x)
        items=list(selected.values())
    else:
        protocol=dict(cells=items,usd=LIMIT,floor=FLOOR,lock=data.digest(LOCK.read_bytes()))
        if (OUT/'protocol.json').exists():
            assert data.read(OUT/'protocol.json')==protocol
        else:
            data.save(OUT/'protocol.json',protocol)
    pending=[]
    for x in items:
        d=folder(x)
        if not d.exists() or not any(d.glob('*.json')):
            if d.exists():
                with (OUT/'interrupted.jsonl').open('a',encoding='utf8') as f:
                    f.write(json.dumps(x)+'\n')
            pending.append(x)
        elif not (d/'attempt.json').exists() and (d/'partial.json').exists():
            data.save(d/'attempt.json',data.read(d/'partial.json'))
        elif (d/'trace.json').exists() and not (d/'locked.json').exists():
            assert data.read(d/'attempt.json')['ledger']['context']==x
            data.save(d/'locked.json',{k:data.digest((d/k).read_bytes()) for k in ('trace.json','attempt.json')})
        elif (d/'locked.json').exists():
            assert all(data.digest((d/k).read_bytes())==v for k,v in data.read(d/'locked.json').items())
        elif not (d/'recovered/locked.json').exists():
            print('excluded unresolved',d.relative_to(OUT),flush=True)
    if not pending:
        return
    pairs=[]
    for i in range(SPEC['workers']):
        host,child=mp.Pipe()
        proc=mp.Process(target=worker,args=(child,OUT),daemon=True)
        proc.start()
        child.close()
        pairs.append((proc,host))
    try:
        if paid:
            load_dotenv(ROOT/'.env')
            core.OUT,core.CAP,core.FLOOR,core.RESERVE=OUT,LIMIT,FLOOR,.006
            meter=Budget()
            meter.data['since_check']=0.
            print('balance',meter.balance,'pending',len(pending),flush=True)
        else:
            meter=None
        with cohort.environment() as catalog:
            inputs={'strict':{p.key:sr.visible(p,catalog) for p in points},'etp':{u:episode.public(ps,catalog) for u,ps in batch.items()}}
            if paid:
                assert all(set(inputs[p])=={x['task'] for x in items if x['benchmark']==p} for p in ARMS)
            print('ready',len(pending),flush=True)
            gate=threading.Lock()
            todo=iter(pending)
            done=Counter()
            bad=Counter()
            consecutive=Counter()
            pause=[0.]
            stop=threading.Event()
            def serve(pair):
                proc,conn=pair
                with requests.Session() as session:
                    while not stop.is_set():
                        while time.monotonic()<pause[0] and not stop.is_set():
                            time.sleep(1)
                        if stop.is_set():
                            break
                        with gate:
                            x=next(todo,None)
                        if x is None:
                            break
                        env=None
                        p=x['benchmark']
                        task=inputs[p][x['task']]
                        conn.send((x,task))
                        while True:
                            op,*args=conn.recv()
                            if op in ('done','failure'):
                                break
                            try:
                                if op=='send':
                                    reply=request(session,meter,*args) if paid else offline(*args)
                                else:
                                    assert p=='etp'
                                    if op=='init':
                                        assert args==[int(x['task'][1]),task]
                                        with episode.LOCK:
                                            env=episode.Environment(*args)
                                        value=None
                                    elif op=='view':
                                        value=env.view()
                                    else:
                                        assert op=='act'
                                        value=env.act(*args),env.answer
                                    reply=('ok',value,None)
                            except Exception as exc:
                                reply=('stop',type(exc).__name__,None)
                                if not isinstance(exc,cohort.prior.ServiceError):
                                    stop.set()
                            conn.send(reply)
                        with gate:
                            key=p+'/'+folder(x).parent.name
                            if op=='failure':
                                print('unresolved',key,x['task'],args,flush=True)
                                bad[str(args)]+=1
                                consecutive[key]+=1
                                if 'HTTP 429' in str(args):
                                    pause[0]=time.monotonic()+30
                                    consecutive[key]=0
                                if paid and (consecutive[key]>=5 or 'drift' in str(args).lower() or
                                    any(code in str(args) for code in ('HTTP 401','HTTP 402','HTTP 403','HTTP 404','Unexpected endpoint'))):
                                    stop.set()
                            else:
                                consecutive[key]=0
                                done[key]+=1
                                n=sum(done.values())
                                if n<=15 or n%50==0 or done[key]==SPEC['units'][p]:
                                    print(time.strftime('%H:%M:%S'),n,key,x['task'],args[0],round(meter.data['cost'],6) if paid else 0,flush=True)
            with ThreadPoolExecutor(max_workers=len(pairs)) as pool:
                list(pool.map(serve,pairs))
            print('done',dict(done),'unresolved',sum(bad.values()),flush=True)
            if not paid:
                assert sum(done.values())==15 and not bad
            if paid:
                meter.balance=backend.balance()
                meter.persist()
                print('balance',meter.balance,flush=True)
    finally:
        for proc,conn in pairs:
            if proc.is_alive():
                conn.send(None)
        for proc,conn in pairs:
            proc.join(5)
            conn.close()

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--run',action='store_true')
    main(parser.parse_args().run)
