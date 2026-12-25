"""Run folder launcher for the frozen API-Bank SkillOrchestra policies."""
import argparse,json,threading,os,math,msvcrt
from pathlib import Path
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
import requests
from dotenv import load_dotenv
import run_bank_controls as cli
import bank_controls as b
import bank_skill_learning as learn
import bank_skill_control as policy
import collect_bank_series as series
from routerlab.litemas_v2 import SPEC

OUT=b.OUT=Path(__file__).resolve().parent
read,save,sha=b.data.read,b.data.save,b.data.digest

class Billing:
    def __init__(self,cap):
        assert __debug__ and 0<cap<=1
        load_dotenv(b.ROOT/'.env')
        series.core.OUT,series.core.CAP,series.core.FLOOR,series.core.RESERVE=OUT,cap,.16,.01
        series.LIMIT=cap
        self.meter=series.Budget()
        self.meter.data['since_check']=0.
        self.local=threading.local()

    def send(self,key):
        path=OUT/'journal'/(key+'.jsonl')
        path.parent.mkdir(parents=True,exist_ok=True)
        def perform(url,body,headers,timeout):
            if url!=b.so.CHAT or body['model'] not in (b.MODEL,b.WORKER):
                raise ValueError('Unexpected destination')
            raw=json.dumps([url,body],sort_keys=True,ensure_ascii=False).encode()
            if (len(raw)+1024)*.06/1e6+body['max_tokens']*.40/1e6>.01:
                raise ValueError('Oversized request')
            if not hasattr(self.local,'session'):self.local.session=requests.Session()
            status,res,cost=series.request(self.local.session,self.meter,url,body,timeout)
            with path.open('a',encoding='utf8') as f:
                f.write(json.dumps(dict(request=sha(raw),status=status,response=res,cost=cost),ensure_ascii=False)+'\n')
            if status=='ok':return res
            exc=(b.Temporary if status=='retry' else RuntimeError)(res)
            exc.billed=cost
            raise exc
        return perform

def parallel(keys,action,bill):
    gate=threading.Lock()
    it=iter(keys)
    progress=Counter()
    def work():
        while True:
            with gate:
                if progress['errors']>=4:return
                k=next(it,None)
            if k is None:return
            try:
                action(k)
                with gate:
                    progress['done']+=1
                    if progress['done']%5==0 or progress['done']==1:
                        print('Ready',progress['done'],'of',len(keys),'cost',round(bill.meter.data['cost'],6),flush=True)
            except Exception as e:
                with gate:
                    print('Pending',k,type(e).__name__,str(e)[:80],flush=True)
                    progress['errors']+=1
    with ThreadPoolExecutor(max_workers=SPEC['workers']) as ex:
        fs=[ex.submit(work) for _ in range(SPEC['workers'])]
        for f in fs:f.result()
    print(progress,flush=True)

def recorded_policy(env,initial,client,**kwargs):
    # Invalid responses end the trajectory at the last executed observation.
    # Do not resample the decision or substitute a default worker.
    try:
        return policy.run_skill(env,initial,client,**kwargs)
    except (ValueError,KeyError,TypeError,AttributeError,OverflowError) as exc:
        tb=exc.__traceback__
        while tb and tb.tb_frame.f_code is not policy.run_skill.__code__:tb=tb.tb_next
        if not tb or not client.events or client.ledger.failed:raise
        frame=tb.tb_frame.f_locals
        last=client.events[-1]
        if last['kind']=='orchestrator' and tb.tb_next and tb.tb_next.tb_frame.f_code is policy.route.__code__:
            reason='invalid_route'
        elif last['response']['choices'][0]['finish_reason']=='length':
            reason='worker_length'
        else:raise
        return dict(initial=initial,steps=frame['steps'],answer=env.answer,stop=reason,
                    dispatches=frame['records'],generations=len(frame['records']),error_type=type(exc).__name__)

def unit(path,ctx,env,task,bill,fn=recorded_policy,**kwargs):
    if path.exists() and not (path/'locked.json').exists():
        raise ValueError('Unresolved trace preserved')
    key=path.relative_to(OUT).as_posix()
    return b.collect(path,ctx,env,task,bill.send(key),fn,**kwargs)

def explore(prepared,bill):
    fit,val=learn.split(prepared[0])
    schedule=policy.openings(prepared,fit)
    def task(uid):
        def rollout(variant,branch=None):
            return unit(OUT/'explore'/uid/variant,b.make_context(b.SKILL,uid,'explore',variant),
                *b.development(uid,prepared),bill,branch=branch,opening=schedule.get(uid))[0]
        base=rollout('base')
        for mode,i in policy.pivots(base).items():
            rollout(mode,(i,base))
    parallel(fit,task,bill)
    rows=learn.bundles(prepared,fit)
    print('Pairs',Counter(t.varied_mode for row in rows for t in row.trajectories[::2]))
    print('Contrasts',{m:sum(len(row.get_contrastive_pairs(m)) for row in rows) for m in b.so.MODES})

def select(prepared,bill):
    val=learn.split(prepared[0])[1]
    opts=learn.candidates(learn.load_book('learn',prepared))
    for c in opts:
        def task(uid):
            unit(OUT/'select'/c.name/uid,b.make_context(b.SKILL,uid,'select',c.name),
                 *b.development(uid,prepared),bill,book=c.handbook)
        parallel(val,task,bill)
    def no_cost(*a,**k):raise ValueError('Missing validation lock')
    learn.select(prepared,no_cost)

def test(prepared,bill):
    import apibank_etp242 as cohort
    book=learn.load_book('select',prepared)
    cli.bind('test_policy',dict(selection=learn.fingerprint(OUT/'select/locked.json')))
    batch=cohort.cohort()
    assert len(batch)==242
    with cohort.environment() as catalog:
        def task(uid):
            initial=b.episode.public(batch[uid],catalog)
            with b.episode.LOCK:
                env=b.episode.Environment(int(uid[1]),initial)
            unit(OUT/'test'/uid,b.make_context(b.SKILL,uid),env,initial,bill,book=book)
        parallel(sorted(batch),task,bill)

def main():
    p=argparse.ArgumentParser()
    p.add_argument('stage',choices=['explore','learn','select','skill'])
    p.add_argument('--run',action='store_true')
    args=p.parse_args()
    prepared,proto=cli.preflight(args.stage)
    if not args.run:return
    with (OUT/'writer.lock').open('a+b') as f:
        f.seek(0)
        msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        cli.bind('protocol',proto)
        bill=Billing(1.)
        if args.stage=='explore':explore(prepared,bill)
        elif args.stage=='learn':learn.fit_book(prepared,bill.send('learn/calls'))
        elif args.stage=='select':select(prepared,bill)
        else:test(prepared,bill)
if __name__=='__main__':main()
