"""Infrastructure exception authorized for the 15-cell series. No reroll of valid responses."""
from dataclasses import asdict
import argparse, time, json
from unittest.mock import patch,Mock
from contextlib import ExitStack
from types import SimpleNamespace
from collections import deque
import requests
from dotenv import load_dotenv
import collect_bank_series as b
from routerlab.litemas_v2.transport import Temporary
from routerlab.apibank import data,episode,backend
from routerlab.litemas_v2.systems import unit

class Boundary(Exception):
    pass

def eligible(record):
    info=record.get('exception',[])
    if len(info)!=3:
        return False
    return info[1]=='Infrastructure failure' and (
        info[2].startswith(('Interrupted','HTTP 400 google/gemini-decision-1-20261111','HTTP 429 ','HTTP 5','HTTP 408 ','HTTP 425 ','ReadTimeout ','ConnectTimeout ',
                            'ConnectionError ','Timeout ','SSLError ','ChunkedEncodingError ')) or (
        info[2]=='ServiceError' and record['ledger']['context']['benchmark']=='etp'))

def resume(ctx,task,meter,http):
    d=b.folder(ctx)
    if (d/'locked.json').exists() or not (d/'attempt.json').exists():
        return
    origin=d/'attempt.json'
    backups=sorted(d.glob('continuation-*.json'))
    prior=backups[-1] if backups else origin
    record=data.read(prior)
    if not eligible(record):
        print('not eligible',d.relative_to(b.OUT),record.get('exception'),flush=True)
        return
    old=record['ledger']
    old_calls=[c for c in old['attempts'] if c['used']]
    assert old['context']==ctx and len(old_calls)==len(record['responses'])
    n=len(old_calls)
    cursor=0
    boundary=None
    previous=data.read(origin)
    payloads=record.get('payloads',[])
    signatures=[]
    operations=[]
    actions=record.get('actions',[])
    online=deque(a for a in actions if a['name'] in b.cohort.prior.ONLINE and a.get('output') is not None)
    successes=[key for key,a in zip(payloads,old['attempts']) if a['used']]
    def send(url,body,headers,timeout):
        nonlocal cursor,boundary
        signature=data.digest(json.dumps([url,body],sort_keys=True,ensure_ascii=False).encode())
        signatures.append(signature)
        if cursor<n:
            if successes:
                assert signature==successes[cursor],('different prefix',cursor)
            prev=old_calls[cursor]
            raw=record['responses'][cursor]
            assert prev['logical']==cursor+1 and prev['requested']==body['model']
            assert prev['request_id']==raw.get('id') and raw.get('model')==prev['actual']
            if 'questions' in body:
                assert next(iter(body['questions']))==prev['role']
            elif body.get('response_format',{}).get('type')=='json_schema':
                assert body['response_format']['json_schema']['name']==prev['role']
            else:
                assert prev['role'] in ('expert','review')
            cursor+=1
            return raw
        if meter is None:
            raise Boundary()
        if boundary is None:
            if payloads and not old['attempts'][-1]['used']:
                assert signature==payloads[-1],'changed request'
            boundary=time.monotonic()
        kind,val,amount=b.request(http,meter,url,body,timeout)
        if kind=='ok':
            return val
        exc=(Temporary if kind=='retry' else RuntimeError)(val)
        exc.billed=amount
        raise exc
    orig=b.cohort.prior.live
    def service(name,args):
        if online:
            a=online.popleft()
            assert a['name']==name and a['arguments']==args
            return a['output']
        if meter is None:
            raise Boundary()
        return orig(name,args)
    trace=None
    try:
        with ExitStack() as stack:
            if ctx['benchmark']=='etp':
                from apis.register_user import RegisterUser
                from apis.appointment_registration import random
                tokens=deque(a['output']['token'] for a in actions if a['name']=='RegisterUser' and a.get('output'))
                ids=deque(int(a['output']) for a in actions if a['name']=='AppointmentRegistration' and a.get('output'))
                generate=RegisterUser.generate_token
                if tokens:
                    stack.enter_context(patch.object(RegisterUser,'generate_token',
                        lambda self:tokens.popleft() if tokens else generate(self)))
                if ids:
                    stack.enter_context(patch('apis.appointment_registration.random',
                        SimpleNamespace(randint=lambda *a:ids.popleft() if ids else random.randint(*a))))
                class Replay(episode.Environment):
                    def act(self,text):
                        a=super().act(text)
                        if len(operations)<len(actions):
                            assert a==actions[len(operations)]
                        operations.append(a)
                        return a
                Replay.service=staticmethod(service)
                stack.enter_context(patch.object(episode,'Environment',Replay))
            trace,ledger,responses=unit(ctx,task,send)
    except Exception as e:
        if meter is None and (isinstance(e,Boundary) or isinstance(e.__cause__,Boundary)):
            assert cursor==n
            print('verified prefix',d.relative_to(b.OUT),n,flush=True)
            return
        if not hasattr(e,'ledger'):
            raise
        ledger,responses=e.ledger,e.responses
        info=[type(e).__name__,str(e)[:120],str(e.__cause__)[:120]]
    assert meter is not None and cursor==n and responses[:n]==record['responses']
    # Preserve original timestamps, IDs and failed sends. Exclude the break and replay.
    for a,c in zip(ledger.attempts[:n],old_calls):
        assert all(a[k]==c[k] for k in ('logical','role','requested','actual','request_id','usage'))
    tail=ledger.attempts[n:]
    prior_count=sum(a['logical']==n+1 for a in old['attempts'])
    for a in tail:
        if a['logical']==n+1:
            a['attempt']+=prior_count
    ledger.attempts=old['attempts']+tail
    gap_end=tail[0]['start'] if tail else ledger.start
    assert gap_end>=old['end']
    ledger.waits=old['waits']+[(old['end'],gap_end)]+ledger.waits
    ledger.start=old['start']
    meta=dict(previous=prior.name,previous_sha=data.digest(prior.read_bytes()),retained=n,
              resumed_at=boundary,exception_policy='infrastructure-only prefix continuation')
    saved=dict(ledger=asdict(ledger),responses=responses,continuation=meta,actions=operations,
               payloads=payloads+signatures[n:] if payloads or not old['attempts'] else [])
    if trace is None:
        data.save(d/('continuation-%03d.json'%(len(backups)+1)),dict(saved,exception=info))
        print('unresolved',d.relative_to(b.OUT),info,flush=True)
        return
    for ev,call in zip(trace['events'],old_calls):
        ev['seconds']=call['end']-call['start']
    out=d/'recovered'
    out.mkdir(exist_ok=False)
    data.save(out/'trace.json',trace)
    data.save(out/'attempt.json',saved)
    data.save(out/'locked.json',{k:data.digest((out/k).read_bytes()) for k in ('attempt.json','trace.json')})
    print('recovered',d.relative_to(b.OUT),'retained',n,'new',len(tail),flush=True)

def main(paid):
    items=b.queue()
    assert data.read(b.OUT/'protocol.json')['cells']==items
    missing=[x for x in items if (b.folder(x)/'attempt.json').exists() and not (
        (b.folder(x)/'locked.json').exists() or (b.folder(x)/'recovered/locked.json').exists())]
    if not missing:
        print('no failures')
        return
    if paid:
        assert not any(b.folder(x).exists() and not (b.folder(x)/'attempt.json').exists() for x in items)
        assert data.read(b.OUT/'meter.json')['pending']==0
        load_dotenv(b.ROOT/'.env')
        b.core.OUT,b.core.CAP,b.core.FLOOR,b.core.RESERVE=b.OUT,b.LIMIT,b.FLOOR,.006
        meter=b.Budget()
        meter.data['since_check']=0.
    else:
        import os
        os.environ['OPENROUTER_API_KEY']='offline'
        meter=None
    manifest,points=data.build(b.BASE)
    assert manifest==data.read(b.ROOT/'manifests/apibank_jev_s42.json')
    batch=b.cohort.cohort()
    with b.cohort.environment() as catalog,requests.Session() as http:
        inputs={'strict':{p.key:b.sr.visible(p,catalog) for p in points},'etp':{u:episode.public(ps,catalog) for u,ps in batch.items()}}
        for x in missing:
            resume(x,inputs[x['benchmark']][x['task']],meter,http)
    if paid:
        meter.balance=backend.balance()
        meter.persist()
        print('balance',meter.balance,flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--run',action='store_true')
    main(parser.parse_args().run)
