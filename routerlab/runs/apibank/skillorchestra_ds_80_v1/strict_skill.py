"""SkillOrchestra on Strict-447, same trained book, no live tool execution."""
from batch_skill import OUT,read,save,sha,parallel,unit,Billing,cli,b,learn,policy,msvcrt
from routerlab.apibank import native,workflow as wf,structured_regeneration as sr
import argparse,json,csv,io,math,statistics
from pathlib import Path
from collections import Counter
from contextlib import redirect_stdout
from routerlab.litemas_v2.metrics import final_attempt
MAN=b.ROOT/'manifests/apibank_jev_s42.json'
CAP=6
def ctx(k):
    return dict(b.make_context(b.SKILL,k),benchmark='strict',run=OUT.name,variant='selected',split='strict447')

def folder(k):
    return OUT/'strict'/k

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


def predict(env,initial,client,*,book):
    assert env is None and set(initial)=={'tools','history','mode'}
    drafts,records=[],[]
    modes=['act']
    if any(t['name']=='ToolSearcher' for t in initial['tools']):modes.insert(0,'search')
    for remaining in range(CAP,0,-1):
        available=modes+(['verify'] if remaining>1 else [])
        entries=policy.catalog(book,available)
        entries['act']['description']='Submit one visible API call with grounded parameters, including read-only calls.'
        if 'search' in available:entries['search']['description']='Submit a ToolSearcher call for a missing API schema.'
        prompt=(wf.RULES+' Choose one mode and give one concrete instruction independent of worker identity. '
            'Search or act submits the next API call. Verify produces an unexecuted draft for another worker. '
            'Return JSON only. Use {"mode":"...","weights":{"skill_id":1.0},"instruction":"..."}. '
            'Give positive weights only to relevant exact skill IDs of that mode. A separate policy selects the worker.')
        state=dict(task=initial,drafts=list(drafts),remaining_generations=remaining,handbook=entries)
        payload=b.so.chat(b.MODEL,prompt,state,1024)
        payload['response_format']=dict(type='json_object')
        response=b.so.call(client,'orchestrator',b.so.CHAT,payload)
        try:
            decision=json.loads(b.so.content(response))
            mode=decision['mode']
            role,weights,scores=policy.choose(entries[mode],decision['weights'])
            instruction=decision['instruction'].strip()
            if not instruction:raise ValueError('Missing instruction')
        except (KeyError,ValueError,TypeError,AttributeError,OverflowError):
            return dict(initial=initial,dispatches=records,
                        prediction=dict(call=None,drafts=drafts,termination='invalid_route'))
        worker=b.so.chat(b.WORKER,wf.RULES+' '+wf.POOL[role]+' '+entries[mode]['description']+wf.FORMAT,
                         dict(task=initial,drafts=list(drafts),instruction=instruction))
        choice=b.so.call(client,role,b.so.CHAT,worker)['choices'][0]
        if choice['finish_reason'] not in ('stop','length'):raise ValueError('Unexpected finish')
        text=(choice['message'].get('content') or '').strip()
        records.append(dict(mode=mode,worker=role,weights=weights,scores=scores,instruction=instruction))
        drafts.append(dict(author=role,mode=mode,call=text,released=mode!='verify'))
        if mode!='verify':
            return dict(initial=initial,dispatches=records,prediction=dict(call=text,drafts=drafts,termination='dispatch'))
    raise ValueError('Budget guard failed')

def verify(k,initial):
    trace,l=b.locked(folder(k))
    assert l.context==ctx(k) and trace['initial']==initial and not l.failed
    calls=[a for a in l.attempts if a['used']]
    events=trace['events']
    assert len(calls)==len(events)
    assert read(folder(k)/'attempt.json')['responses']==[e['response'] for e in events]
    for a,e in zip(calls,events):
        assert a['request_id']==e['response']['id'] and a['actual']==e['payload']['model']
    ds=trace['prediction']['drafts']
    assert len(ds)==len(trace['dispatches'])<=CAP
    assert [x['call'] for x in ds]==[(e['response']['choices'][0]['message'].get('content') or '').strip()
                                      for e in events if e['kind'] in wf.POOL]
    assert trace['prediction']['call']==(ds[-1]['call'] if ds and ds[-1]['released'] else None)
    return trace,l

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
    assert meter['pending']==0
    spent=math.fsum(r['paid_usd'] for r in records)
    assert spent<=meter['cost']+1e-8
    def stats(rows):
        n=len(rows)
        correct=sum(r['quality'] for r in rows)
        return dict(n=n,correct=correct,accuracy=correct/n,m4_correct=sum(x['m4'] for x in rows))
    result=dict(method=b.SKILL,benchmark='API-Bank Strict-447',controller=b.MODEL,worker=b.WORKER,**stats(records),
          levels={str(i):stats([r for r in records if r['level']==i]) for i in (1,2,3)},
          reasons=dict(Counter(r['reason'] for r in records)),observed_usd=spent,
          calls=len(seen),retries=sum(r['retries'] for r in records),mean_seconds=statistics.mean(r['seconds'] for r in records),
          mean_tokens=statistics.mean(r['tokens'] for r in records),normalized_n=sum(r['usd'] is not None for r in records),
          generations=dict(Counter(str(r['generations']) for r in records)),
          skill_only=sum(r['quality']>r['m4'] for r in records),m4_only=sum(r['quality']<r['m4'] for r in records))
    dest=OUT/'strict_results'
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
    args=parser.parse_args()
    ps=setup()
    with native.native(b.BASE) as (catalog,judge):
        tasks=inputs(ps,catalog)
        print('Matched all 447 inputs',flush=True)
        if not (args.run or args.score):return
        prepared,proto=cli.preflight('skill')
        with (OUT/'writer.lock').open('a+b') as lock:
            lock.seek(0)
            msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
            assert read(OUT/'protocol.json')==proto
            book=learn.load_book('select',prepared)
            cli.bind('test_policy',dict(selection=learn.fingerprint(OUT/'select/locked.json')))
            cli.bind('strict_protocol',dict(runner=learn.fingerprint(Path(__file__)),cap=CAP,
                manifest=learn.fingerprint(MAN),handbook=learn.fingerprint(OUT/'select/book.json')))
            if args.run:
                bill=Billing(1.)
                def action(k):unit(folder(k),ctx(k),None,tasks[k],bill,predict,book=book)
                parallel(sorted(tasks),action,bill)
            score(ps,tasks,judge)
if __name__=='__main__':main()
