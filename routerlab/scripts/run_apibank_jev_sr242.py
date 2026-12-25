"""ETP-242 Jev + Qwen with paper Instruction and SR. Offline unless --run is explicitly set."""
import argparse
import sys
from copy import deepcopy
import json
import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from unittest.mock import patch

import requests
from dotenv import load_dotenv
import apibank_etp242 as cohort
import run_apibank_b30 as base
from routerlab.apibank import backend, episode
from routerlab.apibank.data import digest, read, save
from routerlab.config import DecisionModelConfig
from routerlab.litemas import apibank, frozen

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'runs/apibank/etp242_jev114_qwen_sr'
ROUTER = 'typesafe/jev-1.14'
import routerlab.apibank
from routerlab.apibank import etp30, progress
PAPER = ROOT.parents[1]/'paper-apibank/routerlab'
sys.path.append(str(PAPER/'scripts'))
routerlab.apibank.__path__.append(str(PAPER/'src/routerlab/apibank'))
import run_apibank_independent242 as paper

ARMS = ('instruction','structured')
EXPERT = backend.EXPERT
REVIEW = backend.REVIEWER
CAP, FLOOR, RESERVE = 1.20, .16, .004
TLS = threading.local()


class Ledger:
    def __init__(self):
        self.lock = threading.Condition()
        self.path = OUT/'meter.json'
        self.balance = backend.balance()
        self.last = time.monotonic()
        self.data = read(self.path) if self.path.exists() else dict(
            initial=self.balance, cost=0., pending=0, attempts=0, unknown=0)
        self.data['unknown'] += self.data['pending']
        self.data['pending'] = 0
        self.persist()

    def persist(self):
        for attempt in range(8):
            try:
                save(self.path, dict(self.data, latest=self.balance))
                return
            except PermissionError:
                if attempt == 7:
                    raise
                time.sleep(.08)

    def reserve(self):
        with self.lock:
            d = self.data
            while True:
                if time.monotonic()-self.last > 25:
                    self.balance = backend.balance()
                    self.last = time.monotonic()
                spent = max(d['cost']+RESERVE*d['unknown'], d['initial']-self.balance)
                due = (d['pending']+1)*RESERVE
                if spent+due <= min(CAP, d['initial']-FLOOR) and self.balance-due >= FLOOR:
                    break
                if not d['pending']:
                    raise base.pilot.BudgetStop('budget guard')
                self.lock.wait(1)
            d['pending'] += 1
            d['attempts'] += 1
            self.persist()

    def settle(self, amount):
        with self.lock:
            self.data['pending'] -= 1
            if amount is None:
                self.data['unknown'] += 1
                self.last = 0
            else:
                self.data['cost'] += amount
            self.persist()
            self.lock.notify_all()


class Client:
    def __init__(self, uid, meter):
        apibank.Client.__init__(self, meter, DecisionModelConfig(name='jev', provider='openrouter',
                         checkpoint=ROUTER, context_limit=32768, timeout_seconds=45))
        self.guard = lambda: None  # Each HTTP attempt reserves its own charge.
        self.journal = OUT/'journals'/(uid+'.jsonl')
        self.prior = [json.loads(x) for x in self.journal.read_bytes().splitlines()] if self.journal.exists() else []
        self.pos = 0
        for adapter in self.adapters.values():
            adapter.transport = self.transport

    def request(self, kind, state, fn):
        return backend.Backend.request(self, kind, state, fn)

    def transport(self, url, payload, headers, timeout):
        assert url in ('https://openrouter.ai/api/alpha/decisions','https://openrouter.ai/api/v1/chat/completions')
        requested = payload['model']
        if url.endswith('decisions'):
            assert requested == ROUTER
        else:
            assert payload['temperature']==0 and payload['max_tokens']==512
            payload = dict(payload)
            if requested == REVIEW:
                payload['provider'] = paper.sr.REVIEW
            else:
                assert requested == EXPERT
                if payload['messages'][0]['content'].endswith(paper.sr.edit.FORMATS['structured']):
                    payload['response_format'] = {'type':'json_object'}
                payload.update(provider=paper.sr.QWEN, service_tier='flex')
            timeout = max(timeout,180)
        key = digest(json.dumps([url, payload], sort_keys=True, ensure_ascii=False).encode())
        if self.pos < len(self.prior):
            row = self.prior[self.pos]
            assert key == row['key']
            self.pos += 1
            return row['response']
        for attempt in range(5):
            self.meter.reserve()
            amount, data, status = None, None, 0
            try:
                res = TLS.http.post(url, json=payload, headers=headers, timeout=timeout, allow_redirects=False)
                status = res.status_code
                if status == 200:
                    response = res.json()
                    if 'error' in response:
                        status = int(response['error'].get('code', 500))
                    else:
                        usage = response.get('usage') or {}
                        val = usage.get('cost',usage.get('cost_usd'))
                        if val is None or not math.isfinite(float(val)) or float(val)<0:
                            raise RuntimeError('Missing billing data')
                        amount, data = float(val), response
                elif status in (400,401,402,403,404,429):
                    amount = 0.
            except (requests.RequestException, ValueError):
                status = 0
            finally:
                self.meter.settle(amount)
            if data is not None:
                actual = data.get('model','')
                if actual != requested and not (requested == ROUTER and actual.startswith(ROUTER+'-20')):
                    raise RuntimeError('unexpected checkpoint '+str(actual)[:70])
                with self.journal.open('a',encoding='utf8') as f:
                    f.write(json.dumps(dict(key=key,response=data),ensure_ascii=False)+'\n')
                self.pos += 1
                return data
            if status not in (0,408,425,429,500,502,503,504,520,522,524,529):
                raise RuntimeError(f'HTTP {status} for {requested}')
            time.sleep(2**attempt)
        raise RuntimeError('Transient failure '+str(status))


class Instruction(Client, paper.Instruction):
    pass


class Structured(Client, paper.sr.Client):
    pass


def execute(arm,uid,meter,initial):
    c = TLS.client = (Instruction if arm=='instruction' else Structured)(arm+'/'+uid,meter)
    start = time.monotonic()
    result = progress.run_episode(deepcopy(initial),int(uid[1]),c,'jev_progress')
    assert result['initial']==initial and 0<len(result['steps'])<=10
    assert c.pos==len(c.events) and c.pos>=len(c.prior)
    assert 0<sum('raw' in e for e in c.events)<=30
    assert all(not d['masked'] for d in result['decisions'])
    for e in c.events:
        if e['kind'] in ('screen','next_action'):
            assert 'progress' in e['state']
        else:
            assert e['model']==(REVIEW if e['kind']=='review' else EXPERT)
    return dict(episode=uid,mode=arm,events=c.events,resumed=bool(c.prior),
                seconds=time.monotonic()-start,**result)


def protocol():
    frozen.verify()
    old=read(PAPER/'runs/apibank/independent242_v1/protocol.json')
    assert old['models']['qwen']==EXPERT and old['reviewer']==REVIEW
    assert (episode.ACTION_LIMIT,etp30.PER_ACTION,etp30.MULTI_LIMIT)==(10,6,30)
    sources=[Path(m.__file__) for m in (paper,paper.sr,paper.sr.edit,paper.factorial,
                                      progress,episode,etp30,backend,paper.n)]
    manifest=PAPER/cohort.MANIFEST.relative_to(ROOT)
    assert read(manifest)==read(cohort.MANIFEST)
    sources.append(manifest)
    hashes={p.name:digest(p.read_bytes()) for p in sources}
    for k,v in hashes.items():
        assert v==old['hashes'][k],k
    return dict(arms=list(ARMS),router=ROUTER,expert=EXPERT,reviewer=REVIEW,
                mode='jev_progress',cap=CAP,floor=FLOOR,sources=hashes,
                runner=digest(Path(__file__).read_bytes()),tasks=old['tasks'],
                provider=paper.sr.QWEN,review_provider=paper.sr.REVIEW)


def main(args):
    assert __debug__ and 1<=args.jobs<=24
    spec=protocol()
    batch=cohort.cohort()
    assert len(batch)==242
    with cohort.environment() as catalog:
        inputs={u:episode.public(ps,catalog) for u,ps in batch.items()}
        assert spec['tasks']=={u:episode.fingerprint(x) for u,x in inputs.items()}
        queue=[]
        for i,uid in enumerate(sorted(inputs)):
            for arm in (ARMS if i%2==0 else ARMS[::-1]):
                path=OUT/'traces'/arm/(uid+'.json')
                if path.exists():
                    assert read(path)['initial']==inputs[uid]
                else:
                    queue.append((arm,uid))
        print('Matched inputs',len(inputs),'pending',len(queue),flush=True)
        if not args.run or not queue:
            return
        load_dotenv(ROOT/'.env')
        for arm in ARMS:
            (OUT/'journals'/arm).mkdir(parents=True,exist_ok=True)
        base.freeze(OUT/'protocol.json',spec)
        meter=Ledger()
        print('Initial balance',meter.balance,flush=True)
        stop=threading.Event()
        def work(pair):
            if stop.is_set():
                return False
            if not hasattr(TLS,'http'):
                TLS.http=requests.Session()
            arm,uid=pair
            try:
                trace=execute(arm,uid,meter,inputs[uid])
                save(OUT/'traces'/arm/(uid+'.json'),trace)
                return True
            except cohort.prior.ServiceError:
                print('Service unavailable',pair,flush=True)
            except Exception as exc:
                print('Interrupted',pair,type(exc).__name__,str(exc)[:100],flush=True)
                if not str(exc).startswith('Transient'):
                    stop.set()
            return False

        with patch.object(backend,'post_json',lambda *a:TLS.client.transport(*a)):
            completed=484-len(queue)
            if completed==0:
                if not work(queue.pop(0)):
                    raise SystemExit('First episode interrupted')
                completed+=1
                print('First verified',meter.data,flush=True)
            with ThreadPoolExecutor(max_workers=args.jobs) as pool:
                futures=[pool.submit(work,u) for u in queue]
                for f in as_completed(futures):
                    if f.result():
                        completed+=1
                        if completed%20==0:
                            print('Complete',completed,'cost',round(meter.data['cost'],6),flush=True)
        meter.balance=backend.balance()
        meter.persist()
        print('Complete',completed,'ledger',meter.data,'balance',meter.balance,flush=True)
        if completed!=484:
            raise SystemExit(1)


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    parser=argparse.ArgumentParser()
    parser.add_argument('--run',action='store_true')
    parser.add_argument('--jobs',type=int,default=20)
    main(parser.parse_args())
