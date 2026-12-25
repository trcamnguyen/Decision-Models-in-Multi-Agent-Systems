"""Matched ETP-242 LLM arm. Offline unless --run is explicitly set."""
import argparse
import csv
import json
import math
import threading
import time
from collections import Counter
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
OUT = ROOT/'runs/apibank/etp242_core_jev114_deepseek1214'
ROUTER = 'typesafe/jev-1.14'
EXPERT = 'deepseek/deepseek-v4.1-flash-1214'
CAP, FLOOR, RESERVE = .80, .16, .004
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


class Client(apibank.Client):
    def __init__(self, uid, meter):
        super().__init__(meter, DecisionModelConfig(name='jev', provider='openrouter',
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
        assert requested == (ROUTER if url.endswith('decisions') else EXPERT)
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


def main(args):
    assert __debug__ and 1 <= args.jobs <= 24
    run = frozen.prepare('apibank','litemas')
    batch = cohort.cohort()
    with (ROOT/'reports/apibank/episodes.csv').open(encoding='utf-8-sig') as f:
        hashes = {r['episode']:r['trace_sha256'] for r in csv.DictReader(f) if r['mode']=='jev'}
    assert len(batch)==242 and hashes.keys()==batch.keys() and backend.REVIEWER==EXPERT
    with cohort.environment() as catalog:
        inputs = {u:episode.public(ps,catalog) for u,ps in batch.items()}
        queue = []
        for uid, initial in sorted(inputs.items()):
            old = next(d/'jev'/(uid+'.json') for d in (base.ROOT/'etp_s42_b30_jev114_restored',base.OUT)
                       if (d/'jev'/(uid+'.json')).exists())
            assert digest(old.read_bytes())==hashes[uid] and read(old)['initial']==initial,uid
            path = OUT/'traces'/(uid+'.json')
            if path.exists():
                assert read(path)['initial']==initial
            else:
                queue.append(uid)
        print('Matched inputs',len(batch),'pending',len(queue),flush=True)
        if not args.run or not queue:
            return
        load_dotenv(ROOT/'.env')
        (OUT/'journals').mkdir(parents=True,exist_ok=True)
        base.freeze(OUT/'protocol.json',dict(router=ROUTER,expert=EXPERT,reviewer=EXPERT,
            mode='litemas',cap=CAP,floor=FLOOR,cohort=digest(cohort.MANIFEST.read_bytes()),
            lock=digest((ROOT/frozen.LOCK).read_bytes()),runner=digest(Path(__file__).read_bytes()),
            reference=hashes,seed=42,budget=read(ROOT/frozen.SPEC)['benchmarks']['apibank']['budget']))
        meter = Ledger()
        stop = threading.Event()

        def work(uid):
            if stop.is_set():
                return False
            if not hasattr(TLS,'http'):
                TLS.http = requests.Session()
            c = TLS.client = Client(uid,meter)
            started = time.monotonic()
            try:
                result = run(inputs[uid],batch[uid][0].level,c)
                assert c.pos == len(c.events) and c.pos>=len(c.prior)
                assert all(e['progress'] is None for e in result['framework']['decisions'])
                save(OUT/'traces'/(uid+'.json'),dict(episode=uid,mode='litemas',events=c.events,
                     seconds=time.monotonic()-started,resumed=bool(c.prior),**result))
                return True
            except Exception as exc:
                print('Interrupted',uid,type(exc).__name__,str(exc)[:120],flush=True)
                if isinstance(exc,(base.pilot.BudgetStop,AssertionError)) or isinstance(exc,RuntimeError) and not str(exc).startswith('Transient'):
                    stop.set()
                return False

        with patch.object(backend,'EXPERT',EXPERT), patch.object(backend,'post_json',lambda *a:TLS.client.transport(*a)):
            if not work(queue[0]):
                raise SystemExit('First episode interrupted')
            print('First episode verified',queue[0],meter.data,flush=True)
            completed=243-len(queue)
            with ThreadPoolExecutor(max_workers=args.jobs) as pool:
                futures=[pool.submit(work,u) for u in queue[1:]]
                for f in as_completed(futures):
                    if f.result():
                        completed+=1
                        if completed%10==0:
                            print('Complete',completed,'cost',round(meter.data['cost'],6),flush=True)
        meter.balance=backend.balance()
        meter.persist()
        print('Complete',completed,'ledger',meter.data,'balance',meter.balance,flush=True)
        if completed != 242:
            raise SystemExit(1)


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    parser=argparse.ArgumentParser()
    parser.add_argument('--run',action='store_true')
    parser.add_argument('--jobs',type=int,default=20)
    main(parser.parse_args())
