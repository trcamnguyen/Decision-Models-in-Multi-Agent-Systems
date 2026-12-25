import run as r
from pathlib import Path
from autogen_agentchat.teams._group_chat._magentic_one._prompts import ORCHESTRATOR_FINAL_ANSWER_PROMPT
import asyncio,json
class Replay(r.Strict):
    def model(self,kind,messages,response_format=None):
        if messages[-1]['content']==r.FINAL:
            assert not hasattr(self,'terminal')
            self.terminal=[dict(x) for x in messages]
            self.terminal[-1]['content']=ORCHESTRATOR_FINAL_ANSWER_PROMPT.format(task=r.REQUEST+json.dumps(self.initial,ensure_ascii=False))
        return super().model(kind,messages,response_format)
def restore(t):
    class Client:
        pos=0
        def request(self,kind,url,payload):
            e=t['events'][self.pos]
            assert e['payload']==payload and e['kind']==kind,(self.pos,kind)
            self.pos+=1
            return e['response']
    c=Client()
    team=Replay(None,t['initial'],c)
    replay=asyncio.run(team.run())
    assert c.pos==len(t['events'])
    assert replay['prediction']['drafts']==t['prediction']['drafts']
    if len(team.steps)==6:
        assert not hasattr(team,'terminal')
        return None
    return team.terminal

from concurrent.futures import ThreadPoolExecutor
from collections import Counter
from dataclasses import asdict
from contextlib import redirect_stdout
import argparse,csv,math,threading,statistics,io
from routerlab.litemas_v2.metrics import prices,final_attempt
import bank_controls as b

ROOT=r.OUT/'native_final'
def final_folder(k):return ROOT/'predictions'/k

def hashfile(p):return r.sha(p.read_bytes())

def read_final(k,t,source):
    d=final_folder(k)
    hashes=r.read(d/'locked.json')
    assert set(hashes)=={'output.json','attempt.json'}
    assert all(hashfile(d/name)==digest for name,digest in hashes.items())
    out=r.read(d/'output.json')
    assert out['parent']==source
    item=r.read(d/'attempt.json')
    if out['natural']:
        l=b.Ledger(**item['ledger'])
        assert l.context==dict(r.ctx(k),variant='native-final')
        used=[a for a in l.attempts if a['used']]
        assert len(used)==len(item['responses'])==1 and not l.failed
        assert used[0]['actual']==b.MODEL and used[0]['request_id']==item['responses'][0]['id']
        assert out['call']==(item['responses'][0]['choices'][0]['message'].get('content') or '').strip()
        return out,l
    assert item=={} and out['call']==t['prediction']['call']
    return out,None

def prepare(k):
    t,l=b.locked(r.folder(k))
    assert l.context==r.ctx(k)
    source=hashfile(r.folder(k)/'locked.json')
    p=t['prediction']
    natural=len(p['drafts'])<r.CAP and not (p['termination'] or '').startswith('Max rounds')
    messages=restore(t)
    if natural:
        assert messages and messages[-1]['role']=='user'
        req=dict(model=b.MODEL,temperature=0,max_tokens=2048,reasoning={'enabled':False},messages=messages)
    else:
        req=None
    return source,req,p['call']

def plan(keys):
    return {k:prepare(k) for k in keys}

def collect(plans):
    from dotenv import load_dotenv
    import collect_bank_series as series
    import requests
    load_dotenv(b.ROOT/'.env')
    series.core.OUT,series.core.CAP,series.core.FLOOR,series.core.RESERVE=r.OUT,.40,.16,.01
    series.LIMIT=.40
    meter=series.Budget()
    meter.data['since_check']=0.
    assert not meter.data['pending']
    progress=Counter()
    guard=threading.Lock()
    queue=iter(plans)
    abort=threading.Event()
    def serve():
        with requests.Session() as session:
            while not abort.is_set():
                with guard:k=next(queue,None)
                if k is None:return
                source,req,prior=plans[k]
                d=final_folder(k)
                if (d/'locked.json').exists():continue
                if d.exists():
                    print('Unresolved',k,flush=True)
                    continue
                d.mkdir(parents=True,exist_ok=False)
                out=dict(parent=source,natural=req is not None,call=prior)
                details={}
                if req is not None:
                    def send(url,body,headers,timeout):
                        if url!=b.so.CHAT or body['model']!=b.MODEL or body['messages']!=req['messages']:
                            raise ValueError('Unexpected completion')
                        if (len(json.dumps(body,ensure_ascii=False).encode())+1024)*.06/1e6+2048*.4/1e6>.01:
                            raise ValueError('Reservation too small')
                        status,res,cost=series.request(session,meter,url,body,timeout)
                        if status=='ok':return res
                        exc=(b.Temporary if status=='retry' else RuntimeError)(res)
                        exc.billed=cost
                        raise exc
                    c=b.Client(dict(r.ctx(k),variant='native-final'),send)
                    try:
                        response=b.so.call(c,'orchestrator',b.so.CHAT,req)
                        c.ledger.finish()
                        choice=response['choices'][0]
                        if choice['finish_reason'] not in ('stop','length'):raise ValueError('Invalid response')
                        out.update(call=(choice['message'].get('content') or '').strip(),finish=choice['finish_reason'])
                    except Exception as exc:
                        c.ledger.failed=True
                        c.ledger.finish()
                        with guard:
                            progress['failed']+=1
                            print('Unresolved',k,type(exc).__name__,flush=True)
                            if progress['failed']>=3 or meter.data['cost']+.01>.40:abort.set()
                    details=dict(request=req,ledger=asdict(c.ledger),responses=c.wire.responses)
                r.save(d/'attempt.json',details)
                if req is not None and c.ledger.failed:continue
                r.save(d/'output.json',out)
                r.save(d/'locked.json',{name:hashfile(d/name) for name in ('attempt.json','output.json')})
                with guard:
                    progress['locked']+=1
                    if progress['locked']%50==0:print('Ready',progress['locked'],round(meter.data['cost'],6),flush=True)
    with ThreadPoolExecutor(max_workers=r.SPEC['workers']) as pool:
        futures=[pool.submit(serve) for _ in range(r.SPEC['workers'])]
        for f in futures:f.result()
    print('Final step',progress,flush=True)

def score(ps,plans):
    prior_path=r.OUT/'results/points.csv'
    assert r.read(prior_path.parent/'hashes.json')['points.csv']==hashfile(prior_path)
    with prior_path.open(encoding='utf-8-sig') as f:prior={x['task']:x for x in csv.DictReader(f)}
    records=[]
    rates=prices()
    seen=set()
    with r.native.native(b.BASE) as (catalog,judge):
        tasks=r.inputs(ps,catalog)
        assert r.read(r.OUT/'protocol.json')==r.protocol(tasks)
        for p in ps:
            k=p.key
            t,l=r.verify(k,tasks[k])
            source,req,_=plans[k]
            out,extra=read_final(k,t,source)
            assert out['natural']==(req is not None)
            metrics=final_attempt([l],rates)
            logs=[l]
            if extra:
                assert r.read(final_folder(k)/'attempt.json')['request']==req
                logs.append(extra)
                end=final_attempt([extra],rates)
                for field in ('usd','paid_usd','seconds','tokens'):
                    metrics[field]=metrics[field]+end[field] if None not in (metrics[field],end[field]) else None
            for ledger in logs:
                for a in ledger.attempts:
                    if a['used']:
                        assert a['request_id'] and a['request_id'] not in seen
                        seen.add(a['request_id'])
            with redirect_stdout(io.StringIO()):
                verdict=judge(p,out['call'])
            records.append(dict(task=k,episode=p.episode,level=p.level,quality=int(verdict['correct']),
              reason=verdict['reason'],worker_only=int(prior[k]['quality']),m4=int(prior[k]['m4']),
              generations=len(t['prediction']['drafts']),natural=int(out['natural']),
              requests=sum(a['used'] for z in logs for a in z.attempts),
              retries=sum(not a['used'] for z in logs for a in z.attempts),
              sha=hashfile(final_folder(k)/'output.json'),**metrics))
    m=r.read(r.OUT/'meter.json')
    assert len(records)==447 and m['unknown']==m['pending']==0
    assert m['attempts']==sum(x['requests']+x['retries'] for x in records)
    assert math.isclose(math.fsum(x['paid_usd'] for x in records),m['cost'],abs_tol=1e-8)
    def stats(rows):
        n=len(rows)
        correct=sum(x['quality'] for x in rows)
        return dict(n=n,correct=correct,accuracy=correct/n if n else None,
            worker_only=sum(x['worker_only'] for x in rows),m4=sum(x['m4'] for x in rows))
    summary=dict(benchmark='API-Bank Strict-447',method=b.MAG,controller=b.MODEL,worker=b.WORKER,
        **stats(records),levels={str(i):stats([x for x in records if x['level']==i]) for i in (1,2,3)},
        no_worker=stats([x for x in records if not x['generations']]),
        with_worker=stats([x for x in records if x['generations']]),
        final_calls=sum(x['natural'] for x in records),calls=len(seen),retries=m['attempts']-len(seen),
        observed_usd=m['cost'],added_usd=m['cost']-r.read(r.OUT/'results/summary.json')['observed_usd'],
        mean_tokens=statistics.mean(x['tokens'] for x in records),
        mean_active_seconds=statistics.mean(x['seconds'] for x in records),
        normalized_n=sum(x['usd'] is not None for x in records),
        reasons=dict(Counter(x['reason'] for x in records)),
        magentic_only=sum(x['quality']>x['m4'] for x in records),m4_only=sum(x['quality']<x['m4'] for x in records),
        protocol='AutoGen native final answer for natural stops only. At budget stop submit last worker call. No answer extraction or fallback. Original Strict dialogue and worker cap preserved.',
        timing='Sum of active phase times. Excludes time between phases and replay; not continuous end-to-end latency.')
    dest=ROOT/'results'
    if dest.exists():
        assert r.read(dest/'summary.json')==summary
    else:
        dest.mkdir()
        with (dest/'points.csv').open('w',encoding='utf-8-sig',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=list(records[0]))
            writer.writeheader()
            writer.writerows(records)
        r.save(dest/'summary.json',summary)
        r.save(dest/'hashes.json',{p.name:hashfile(p) for p in dest.iterdir()})
    print(json.dumps(summary),flush=True)

def main():
    import msvcrt
    parser=argparse.ArgumentParser()
    parser.add_argument('--run',action='store_true')
    parser.add_argument('--score',action='store_true')
    args=parser.parse_args()
    ps=r.setup()
    keys=[p.key for p in ps if (r.folder(p.key)/'locked.json').exists()]
    plans=plan(keys)
    print('Replay matched',len(plans),'natural',sum(y is not None for _,y,_ in plans.values()),flush=True)
    if not (args.run or args.score):return
    assert len(keys)==len(ps)==447 and (r.OUT/'results/summary.json').exists()
    with (r.OUT/'writer.lock').open('a+b') as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        protocol=dict(source=hashfile(r.OUT/'protocol.json'),code=hashfile(Path(__file__)),
            prompt=ORCHESTRATOR_FINAL_ANSWER_PROMPT,cap_usd=.40,worker=b.WORKER,orchestrator=b.MODEL,
            parent={k:x[0] for k,x in plans.items()})
        path=ROOT/'protocol.json'
        if path.exists():assert r.read(path)==protocol
        elif args.run:r.save(path,protocol)
        else:raise ValueError('Missing protocol')
        if args.run:collect(plans)
        if all((final_folder(k)/'locked.json').exists() for k in keys):score(ps,plans)
        else:print('Unresolved', [k for k in keys if not (final_folder(k)/'locked.json').exists()])

if __name__=='__main__':main()
