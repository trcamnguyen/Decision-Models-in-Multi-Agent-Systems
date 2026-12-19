"""Train-100: same LiteMAS controller, Nemotron decisions, free until verified daily exhaustion."""
import argparse
import hashlib
import json
import math
import threading
import time
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import requests
from dotenv import load_dotenv

import run_apibank_dev100 as train
from routerlab.apibank import backend, episode, progress
from routerlab.apibank.data import read, save, digest
from routerlab.config import DecisionModelConfig
from routerlab.decision_models import build_decision_adapter, DecisionHTTPError

dev = train.dev
OUT = train.base.ROOT/'dev100_nemotron_v1'
MODEL = 'nvidia/nemotron-3.5-decision-8b'
FREE = MODEL+':free'
ENDPOINT = 'https://openrouter.ai/api/v1/decisions'
CHAT = 'https://openrouter.ai/api/v1/chat/completions'
FLOOR = .16
TLS = threading.local()


def now():
    return datetime.now(timezone.utc).isoformat()


def account(route):
    for attempt in range(5):
        try:
            res=requests.get('https://openrouter.ai/api/v1/'+route,headers=backend.headers(),timeout=20)
            res.raise_for_status()
            return res.json()['data']
        except (requests.RequestException,ValueError,KeyError):
            if attempt==4:
                raise
            time.sleep(2**attempt)


def balance():
    r=account('credits')
    return r['total_credits']-r['total_usage']


def quota():
    q=account('key')['free_model_daily_requests']
    return {k:int(q[k]) for k in ('limit','used','remaining')}


class Tier:
    def __init__(self,folder):
        self.folder=folder
        self.lock=threading.Lock()
        self.window=deque()
        self.pause=0
        self.remaining=0
        self.paid=False
        self.refresh()

    def refresh(self):
        q=quota()
        self.paid=q['remaining']==0
        self.remaining=min(q['remaining'],100)
        item=dict(time=now(),**q)
        with (self.folder/'quota.jsonl').open('a',encoding='utf8') as f:
            f.write(json.dumps(item)+'\n')
        print('Quota',item,flush=True)

    def select(self):
        with self.lock:
            if self.paid:
                return MODEL
            if self.remaining==0:
                self.refresh()
                if self.paid:
                    return MODEL
            while True:
                t=time.monotonic()
                while self.window and t-self.window[0]>=61:
                    self.window.popleft()
                delay=max(self.pause-t,self.window[0]+61-t if len(self.window)>=20 else 0)
                if delay<=0:
                    break
                time.sleep(delay)
            self.window.append(time.monotonic())
            self.remaining-=1
            return FREE

    def limited(self,delay):
        with self.lock:
            if not self.paid:
                self.refresh()
                if not self.paid:
                    self.pause=max(self.pause,time.monotonic()+delay)


class Ledger:
    def __init__(self,folder,cap):
        self.path=folder/'meter.json'
        self.cond=threading.Condition()
        self.cap=cap
        self.current=balance()
        self.last=time.monotonic()
        self.state=read(self.path) if self.path.exists() else dict(
            initial=self.current,started=now(),cost=0,requests=0,errors=0,unknown=0,
            free=0,paid=0,gen=0)
        self.inflight=0
        self.persist()

    def persist(self):
        for i in range(12):
            try:
                save(self.path,dict(self.state,latest=self.current,inflight=self.inflight,updated=now()))
                return
            except PermissionError:
                if i==11: raise
                time.sleep(.04)

    def reserve(self):
        with self.cond:
            while True:
                if time.monotonic()-self.last>35:
                    self.current=balance()
                    self.last=time.monotonic()
                spent=max(self.state['cost'],self.state['initial']-self.current)
                reserve=.004*(self.inflight+1)
                if spent+reserve<=self.cap and self.current-reserve>=FLOOR:
                    self.inflight+=1
                    return
                if not self.inflight:
                    raise train.pilot.BudgetStop('Account reserve or batch cap reached')
                self.cond.wait(2)

    def finish(self,model,res):
        with self.cond:
            self.inflight-=1
            self.state['requests']+=1
            if res is None:
                self.state['errors']+=1
                self.last=0
            else:
                self.state['free' if model==FREE else 'paid' if model==MODEL else 'gen']+=1
                u=res.get('usage') or {}
                cost=u.get('cost',u.get('cost_usd'))
                if cost is None:
                    self.state['unknown']+=1
                    self.last=0
                self.state['cost']+=float(cost or 0)
            if self.state['requests']%100==0:
                print('Usage',self.state,flush=True)
            self.persist()
            self.cond.notify_all()


class Transport:
    """One append-only per-episode response journal. Replay a saved prefix after interruption."""
    def __init__(self,folder,method,uid,tier,meter):
        self.path=folder/'journals'/method/(uid+'.jsonl')
        self.path.parent.mkdir(exist_ok=True,parents=True)
        self.records=deque(json.loads(x) for x in self.path.read_bytes().splitlines()) if self.path.exists() else deque()
        self.tier=tier
        self.meter=meter
        self.entries=[]

    def __call__(self,url,payload,headers,timeout):
        assert url in (CHAT,ENDPOINT)
        key=hashlib.sha256(json.dumps([url,payload],sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        if self.records:
            r=self.records.popleft()
            if r['key']!=key:
                raise RuntimeError('Resume input drift')
            self.entries.append(r['requested'])
            return r['response']
        for attempt in range(9):
            model=self.tier.select() if url==ENDPOINT else payload['model']
            assert model in (MODEL,FREE,backend.EXPERT,backend.REVIEWER)
            body=dict(payload,model=model)
            if not hasattr(TLS,'http'):
                TLS.http=requests.Session()
            self.meter.reserve()
            response=None
            status=0
            delay=min(45,2**attempt)
            try:
                result=TLS.http.post(url,json=body,headers=headers,timeout=timeout,allow_redirects=False)
                status=result.status_code
                if status==200:
                    obj=result.json()
                    if 'error' in obj:
                        status=int(obj['error'].get('code') or 500)
                    else:
                        response=obj
                if status==429:
                    retry=result.headers.get('Retry-After','')
                    delay=min(120,max(5,int(retry))) if retry.isdigit() else 15
            except (requests.RequestException,ValueError):
                status=0
            finally:
                self.meter.finish(model,response)
            if response is not None:
                actual=response.get('model','')
                if not (actual==model or (url==ENDPOINT and
                         (actual==MODEL or actual==FREE or actual.startswith(MODEL+'-20')))):
                    raise RuntimeError('Unexpected model '+str(actual)[:100])
                if url==ENDPOINT and model==FREE and float(response.get('usage',{}).get('cost') or 0)>0:
                    raise RuntimeError('Unexpected charge for free endpoint')
                rec=dict(key=key,requested=model,time=now(),response=response)
                with self.path.open('a',encoding='utf8') as f:
                    f.write(json.dumps(rec,ensure_ascii=False)+'\n')
                self.entries.append(model)
                return response
            if status==429 and model==FREE:
                self.tier.limited(delay)
                continue
            if status not in (0,408,425,429,500,502,503,504,520,522,524,529):
                raise RuntimeError(f'OpenRouter status {status} for {model}')
            time.sleep(delay)
        raise RuntimeError('Transient failures exhausted retries')


class Client(episode.EpisodeBackend):
    def __init__(self,transport):
        self.events=[]
        self.guard=lambda:None
        config=DecisionModelConfig(name='jev',provider='openrouter',checkpoint=MODEL,
                                   base_url=ENDPOINT,context_limit=131072,timeout_seconds=60)
        self.adapters={}
        for c in (episode.SCREEN,episode.ROUTE):
            a=build_decision_adapter(config,contract=c)[1]
            a.transport=transport
            self.adapters[c.name]=a
        self.transport=transport

    def request(self,kind,state,fn):
        result=backend.Backend.request(self,kind,state,fn)
        self.events[-1]['requested']=self.transport.entries[-1]
        return result


def run_all(folder,cap,jobs):
    tasks,banks,fixtures=dev.load()
    protocol=dict(train.protocol(cap),router=MODEL,free=FREE,endpoint=ENDPOINT,
                  runner_sha=digest(Path(__file__).read_bytes()))
    train.base.freeze(folder/'protocol.json',protocol)
    ids=list(train.schedule(tasks,train.METHODS))
    assert len(set(ids))==len(ids)==300
    pending=[]
    for uid,method in ids:
        p=folder/method/(uid+'.json')
        if p.exists():
            t=read(p)
            assert (t['episode'],t['mode'],t['initial'])==(uid,method,tasks[uid]['initial'])
            assert t['proxy']==dev.summarize(t,fixtures[uid])
        else:
            pending.append((uid,method))
    print('Pending',len(pending),flush=True)
    if pending:
        load_dotenv(train.pilot.BASE/'.env')
        meter=Ledger(folder,cap)
        print('Balance',meter.current,'cap',cap,flush=True)
        tier=Tier(folder)
        stop=threading.Event()
        def work(uid,method):
            if stop.is_set():
                return False
            task=tasks[uid]
            TLS.env=dev.Replay(task,banks.get(str(task['level']),{}),fixtures[uid])
            TLS.transport=Transport(folder,method,uid,tier,meter)
            client=Client(TLS.transport)
            start=time.monotonic()
            try:
                result=progress.run_episode(task['initial'],task['level'],client,method)
                assert not TLS.transport.records and len(client.events)==len(TLS.transport.entries)
                result['proxy']=dev.summarize(result,fixtures[uid])
                save(folder/method/(uid+'.json'),dict(episode=uid,mode=method,events=client.events,
                     seconds=time.monotonic()-start,**result))
                return True
            except Exception as exc:
                print('Interrupted',uid,method,type(exc).__name__,str(exc)[:150],flush=True)
                stop.set()
                return False

        with patch.object(episode,'Environment',lambda *_:TLS.env),patch.object(
                backend,'post_json',lambda *args:TLS.transport(*args)),ThreadPoolExecutor(max_workers=jobs) as pool:
            n=300-len(pending)
            for future in as_completed([pool.submit(work,*pair) for pair in pending]):
                n+=int(future.result())
                if n%10==0 and not stop.is_set():
                    print('Completed',n,round(meter.state['cost'],6),flush=True)
        meter.current=balance()
        meter.persist()
        print('Completed',n,'usage',meter.state,'balance',meter.current,flush=True)
        if n<300:
            raise SystemExit(1)
    for m in train.METHODS:
        paths=[folder/m/(uid+'.json') for uid in tasks]
        train.base.freeze(folder/m/'locked.json',{p.stem:digest(p.read_bytes()) for p in paths})
        summary=train.scores(read(p) for p in paths)
        save(folder/m/'summary.json',summary)
        print(m,summary)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--run',action='store_true')
    parser.add_argument('--max-usd',type=float)
    parser.add_argument('--jobs',type=int,default=12)
    args=parser.parse_args()
    if not __debug__: raise RuntimeError('Assertions required')
    dev.check()
    if args.run:
        if not args.max_usd or not 0<args.max_usd<=1.12 or not 1<=args.jobs<=24:
            parser.error('Require 0 < --max-usd <= 1.12 and 1-24 workers')
        run_all(OUT,args.max_usd,args.jobs)
