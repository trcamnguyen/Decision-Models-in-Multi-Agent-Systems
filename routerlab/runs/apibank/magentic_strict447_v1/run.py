"""Isolated Magentic-One Strict-447 run. No changes to frozen benchmark or ETP."""
import argparse,asyncio,csv,io,json,math,os,statistics,threading,time
from collections import Counter
from contextlib import redirect_stdout
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from dataclasses import asdict
from autogen_agentchat.teams import MagenticOneGroupChat
from autogen_agentchat.conditions import FunctionalTermination
import bank_controls as b
from estimate_bank_controls import Offline
from routerlab.toolsandbox.native_magentic import ToolSandboxParticipant,LedgerClient
from routerlab.apibank import workflow as wf,structured_regeneration as sr,native
from routerlab.litemas_v2 import SPEC
from routerlab.litemas_v2.metrics import final_attempt

OUT=Path(__file__).resolve().parent
MAN=b.ROOT/'manifests/apibank_jev_s42.json'
read,save,sha=b.data.read,b.data.save,b.data.digest
FINAL='STRICT_SUBMIT_LAST_WORKER_DRAFT'
REQUEST=(wf.RULES+' Delegate the next API call to a team member. '
         'The team produces drafts only. No call will be executed in this dialogue. '
         'When the latest worker draft is ready, mark the request satisfied. '
         'The latest worker draft will be submitted verbatim.'+wf.FORMAT+'\n')
CAP=6

class Strict(b.Magentic):
    def model(self,kind,messages,response_format=None):
        # Strict STOP hands off the latest worker output without model rewriting.
        if messages[-1]['content']==FINAL:
            return dict(text=self.steps[-1]['call'] if self.steps else '',finish_reason='stop',
                        usage=dict(input_tokens=0,output_tokens=0))
        return super().model(kind,messages,response_format)

    def dispatch(self,role,instruction,context):
        assert len(self.steps)<CAP and role in wf.POOL
        state=dict(task=self.initial,drafts=list(self.steps),remaining_generations=CAP-len(self.steps),
                   instruction=instruction)
        payload=b.so.chat(b.WORKER,wf.RULES+' '+wf.POOL[role]+wf.FORMAT,state)
        choice=b.so.call(self.client,role,b.so.CHAT,payload)['choices'][0]
        if choice['finish_reason'] not in ('stop','length'):
            raise ValueError('Missing worker result')
        raw=(choice['message'].get('content') or '').strip()
        self.steps.append(dict(author=role,call=raw))
        return json.dumps(dict(unexecuted_draft=self.steps[-1],remaining_generations=CAP-len(self.steps)),
                          ensure_ascii=False)

    async def run(self):
        members=[ToolSandboxParticipant(self,k,v) for k,v in wf.POOL.items()]
        group=MagenticOneGroupChat(members,LedgerClient(self),max_turns=CAP-1,
            final_answer_prompt=FINAL,termination_condition=FunctionalTermination(lambda m:len(self.steps)>=CAP))
        finished=await group.run(task=REQUEST+json.dumps(self.initial,ensure_ascii=False))
        return dict(initial=self.initial,coordination=self.coordination,
            prediction=dict(call=self.steps[-1]['call'] if self.steps else None,
                            drafts=self.steps,termination=finished.stop_reason))

def predict(env,initial,client):
    assert env is None and set(initial)=={'mode','tools','history'}
    return asyncio.run(Strict(None,initial,client).run())

def ctx(k):
    return dict(b.make_context(b.MAG,k),benchmark='strict',run=OUT.name,variant='last-worker',split='strict447')

def folder(k):
    return OUT/'predictions'/k

def setup():
    assert __debug__
    b.check()
    manifest,points=b.data.build(b.BASE)
    assert manifest==read(MAN) and len(points)==447 and len({p.episode for p in points})==150
    return points

def inputs(points,catalog):
    tasks={}
    for p in points:
        task=sr.visible(p,catalog)
        d=b.BASE/'v2_remaining/strict/M4_deepseek'/p.key
        if (d/'recovered/locked.json').exists(): d=d/'recovered'
        assert sha((d/'trace.json').read_bytes())==read(d/'locked.json')['trace.json']
        assert task==read(d/'trace.json')['events'][0]['state']['task'],p.key
        tasks[p.key]=task
    return tasks

def protocol(tasks):
    return dict(name=b.MAG,seed=42,model=b.MODEL,worker=b.WORKER,
          worker_limit=CAP,worker_tokens=512,orchestrator_tokens=2048,
          version=b.CONFIG['auto_gen'],rule=REQUEST,
          submit='Last unexecuted worker draft on native stop or budget. No draft is invalid.',
          manifest=sha(MAN.read_bytes()),runner=sha(Path(__file__).read_bytes()),
          controls=sha(Path(b.__file__).read_bytes()),locked_source=sha((b.ROOT/'configs/litemas/v2.offline.lock.json').read_bytes()),
          inputs={k:sha(json.dumps(t,sort_keys=True,ensure_ascii=False).encode()) for k,t in tasks.items()})

def offline(points,tasks,judge):
    for level in (1,2,3):
        p=next(x for x in points if x.level==level)
        for n in (0,1,2,6):
            calls=["[Mock(value='"+str(i)+"')]" for i in range(n)]
            sim=Offline(calls,final_after=n)
            trace,l,_=b.execute(ctx(p.key),None,tasks[p.key],sim,predict)
            pred=trace['prediction']
            assert pred['call']==(calls[-1] if calls else None) and len(pred['drafts'])==n
            assert not judge(p,pred['call'])['correct']
            assert all(e['payload']['model'] in (b.WORKER,b.MODEL) for e in trace['events'])
        print('fixture OK',level,flush=True)
    print('Verified identical M4 public inputs',len(tasks),Counter(k[:2] for k in tasks),flush=True)

def verify(k,initial):
    trace,ledger=b.locked(folder(k))
    assert ledger.context==ctx(k) and trace['initial']==initial and not ledger.failed
    used=[a for a in ledger.attempts if a['used']]
    workers=[a for a in used if a['role']=='expert']
    events=trace['events']
    assert len(used)==len(events)
    resp=read(folder(k)/'attempt.json')['responses']
    assert resp==[e['response'] for e in events]
    for a,e in zip(used,events):
        assert a['request_id']==e['response']['id'] and a['actual']==e['payload']['model']
    drafts=trace['prediction']['drafts']
    assert len(workers)==len(drafts)<=CAP
    assert drafts==[dict(author=e['kind'],call=(e['response']['choices'][0]['message'].get('content') or '').strip())
                    for e in events if e['kind'] in wf.POOL]
    assert trace['prediction']['call']==(drafts[-1]['call'] if drafts else None)
    return trace,ledger

def collect(tasks,limit):
    from dotenv import load_dotenv
    import collect_bank_series as series
    import requests
    assert math.isfinite(limit) and 0<limit<=.40
    pending=[]
    for k,initial in tasks.items():
        if (folder(k)/'locked.json').exists():
            verify(k,initial)
        elif not folder(k).exists():
            pending.append(k)
        else:
            print('Unresolved preserved',k)
    if not pending:return
    load_dotenv(b.ROOT/'.env')
    series.core.OUT,series.core.CAP,series.core.FLOOR,series.core.RESERVE=OUT,limit,.16,.01
    series.LIMIT=limit
    meter=series.Budget()
    meter.data['since_check']=0.
    print('Start',len(pending),'cap',limit,flush=True)
    stop=threading.Event()
    guard=threading.Lock()
    work=iter(pending)
    counts=Counter()

    def serve():
        with requests.Session() as session:
            while not stop.is_set():
                with guard:
                    uid=next(work,None)
                if not uid:return
                journal=OUT/'journals'/(uid+'.jsonl')
                journal.parent.mkdir(exist_ok=True,parents=True)
                def send(url,body,headers,timeout):
                    if url!=b.so.CHAT or body['model'] not in (b.MODEL,b.WORKER):
                        raise ValueError('Unexpected endpoint')
                    key=json.dumps([url,body],sort_keys=True,ensure_ascii=False).encode()
                    if (len(key)+1024)*.06/1e6+body['max_tokens']*.4/1e6>.01:
                        raise ValueError('Reservation too small')
                    status,res,cost=series.request(session,meter,url,body,timeout)
                    with journal.open('a',encoding='utf8') as f:
                        f.write(json.dumps(dict(payload_hash=sha(key),status=status,response=res,bill=cost),ensure_ascii=False)+'\n')
                    if status=='ok':return res
                    ex=(b.Temporary if status=='retry' else RuntimeError)(res)
                    ex.billed=cost
                    raise ex
                try:
                    b.collect(folder(uid),ctx(uid),None,tasks[uid],send,predict)
                    verify(uid,tasks[uid])
                    with guard:
                        counts['locked']+=1
                        if counts['locked']%10==0 or counts['locked']<=3:
                            print('Locked',counts['locked'],uid,'USD',round(meter.data['cost'],6),flush=True)
                except Exception as exc:
                    with guard:
                        counts['failed']+=1
                        print('Pending',uid,type(exc).__name__,flush=True)
                        if (not journal.exists() or counts['failed']>=4 or
                                'budget guard' in str(exc.__cause__) or meter.data['cost']+.01>limit):
                            stop.set()
    with ThreadPoolExecutor(max_workers=SPEC['workers']) as pool:
        jobs=[pool.submit(serve) for _ in range(SPEC['workers'])]
        for j in jobs:j.result()
    print('Collection',counts,flush=True)

def score(points,tasks,judge):
    records=[]
    seen=set()
    rates=b.prices()
    previous=b.ROOT/'reports/apibank/v2_remaining'
    paired=previous/'strict_units.csv'
    assert sha(paired.read_bytes())==read(previous/'hashes.json')[paired.name]
    with paired.open(encoding='utf-8-sig') as f:
        m4={r['task']:int(r['quality']) for r in csv.DictReader(f) if r['method']=='M4' and r['router']=='deepseek'}
    assert set(m4)==set(tasks)
    for p in points:
        k=p.key
        if not (folder(k)/'locked.json').exists():continue
        trace,l=verify(k,tasks[k])
        used=[a for a in l.attempts if a['used']]
        for a in used:
            assert a['request_id'] and a['request_id'] not in seen
            seen.add(a['request_id'])
        call=trace['prediction']['call']
        with redirect_stdout(io.StringIO()):
            r=judge(p,call)
        metrics=final_attempt([l],rates)
        records.append(dict(task=k,episode=p.episode,level=p.level,quality=int(r['correct']),
               reason=r['reason'],m4=m4[k],generations=len(trace['prediction']['drafts']),
               requests=len(used),retries=len(l.attempts)-len(used),sha=read(folder(k)/'locked.json')['trace.json'],**metrics))
    print('Scored',len(records),flush=True)
    if len(records)!=447:
        print('Remaining',[k for k in tasks if not (folder(k)/'locked.json').exists()][:10])
        return
    meter=read(OUT/'meter.json')
    assert meter['pending']==0 and meter['unknown']==0
    assert meter['attempts']==sum(r['requests']+r['retries'] for r in records)
    assert math.isclose(meter['cost'],math.fsum(r['paid_usd'] for r in records),abs_tol=1e-8)
    def stats(rows):
        n=len(rows)
        correct=sum(r['quality'] for r in rows)
        return dict(n=n,correct=correct,accuracy=correct/n,m4_correct=sum(x['m4'] for x in rows))
    result=dict(method=b.MAG,benchmark='API-Bank Strict-447',controller=b.MODEL,worker=b.WORKER,**stats(records),
          levels={str(i):stats([r for r in records if r['level']==i]) for i in (1,2,3)},
          reasons=dict(Counter(r['reason'] for r in records)),observed_usd=meter['cost'],
          calls=len(seen),retries=meter['attempts']-len(seen),mean_seconds=statistics.mean(r['seconds'] for r in records),
          mean_tokens=statistics.mean(r['tokens'] for r in records),normalized_n=sum(r['usd'] is not None for r in records),
          generations=dict(Counter(str(r['generations']) for r in records)),
          magentic_only=sum(r['quality']>r['m4'] for r in records),m4_only=sum(r['quality']<r['m4'] for r in records))
    dest=OUT/'results'
    if dest.exists():
        assert read(dest/'summary.json')==result
    else:
        dest.mkdir()
        with (dest/'points.csv').open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.DictWriter(f,fieldnames=list(records[0]))
            w.writeheader()
            w.writerows(records)
        save(dest/'summary.json',result)
        save(dest/'hashes.json',{p.name:sha(p.read_bytes()) for p in dest.iterdir()})
    print(json.dumps(result))

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--run',action='store_true')
    parser.add_argument('--score',action='store_true')
    parser.add_argument('--max-usd',type=float)
    args=parser.parse_args()
    ps=setup()
    print('Manifest OK',len(ps),flush=True)
    with native.native(b.BASE) as (catalog,judge):
        tasks=inputs(ps,catalog)
        offline(ps,tasks,judge)
        if not (args.run or args.score):return
        with (OUT/'writer.lock').open('a+b') as guard:
            import msvcrt
            guard.seek(0)
            msvcrt.locking(guard.fileno(),msvcrt.LK_NBLCK,1)
            path=OUT/'protocol.json'
            spec=protocol(tasks)
            if path.exists():assert read(path)==spec
            elif args.run:save(path,spec)
            else:raise ValueError('No locked protocol')
            if args.run:collect(tasks,args.max_usd)
            score(ps,tasks,judge)

if __name__=='__main__':main()
