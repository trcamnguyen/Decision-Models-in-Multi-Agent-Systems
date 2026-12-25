"""Continue interrupted API-Bank test without repeating inference."""
import time,json,msvcrt,threading
import batch_skill as x
import apibank_etp242 as cohort
b=x.b
OUT=x.OUT
offline={'L3-'+str(i) for i in [123,125,129,131,132]}
local=threading.local()

def service(name,args):
    try:
        output=cohort.prior.live(name,args)
        source='live'
    except cohort.prior.ServiceError:
        raise
    if name=='Translate':
        p=OUT/'service_log'/(local.uid+'.jsonl')
        p.parent.mkdir(exist_ok=True)
        with p.open('a',encoding='utf-8') as f:
            f.write(json.dumps(dict(name=name,args=args,source=source,output=output),ensure_ascii=False)+'\n')
    return output

def recover(uid,env,initial,book,bill):
    d=OUT/'test'/uid
    target=d/'resumed'
    if (target/'locked.json').exists():return b.locked(target)
    old=x.read(d/'attempt.json')
    ctx=b.make_context(b.SKILL,uid)
    led=old['ledger']
    rows=led['attempts'][:-2]
    failed=led['attempts'][-2:]
    assert all(not r['used'] and r['error']=='Temporary' and r['billed']==0 for r in failed)
    assert old['error']=='RuntimeError' and led['failed'] and led['context']==ctx
    assert len(rows)==len(old['responses'])==len(old['events']) and all(r['used'] for r in rows)
    assert led['end']<=time.monotonic() and len(led['waits'])==1
    journal=[json.loads(line) for line in (OUT/'journal/test'/(uid+'.jsonl')).read_bytes().splitlines()]
    assert len(journal)==len(rows)+2 and [r['response'] for r in journal[:-2]]==old['responses']
    assert all(x['status']=='retry' and 'HTTP 429' in x['response'] for x in journal[-2:])
    assert journal[-1]['request']==journal[-2]['request']
    assert not (d/'attempt_continuation.json').exists()
    assert not target.exists()
    send=bill.send('test/'+uid)
    index=0
    def resume(url,body,headers,timeout):
        nonlocal index
        if index<len(rows):
            key=x.sha(json.dumps([url,body],sort_keys=True,ensure_ascii=False).encode())
            assert key==journal[index]['request'] and journal[index]['status']=='ok'
            index+=1
            return old['responses'][index-1]
        if index==len(rows):
            key=x.sha(json.dumps([url,body],sort_keys=True,ensure_ascii=False).encode())
            assert key==journal[-1]['request']
        index+=1
        return send(url,body,headers,timeout)
    def replay(env,initial,c,**kwargs):
        tr=x.recorded_policy(env,initial,c,**kwargs)
        assert index>len(rows) and c.events[:len(rows)]==old['events']
        for a,r in zip(c.ledger.attempts,rows):
            assert a['request_id']==r['request_id'] and a['billed']==r['billed']
        gap_end=c.ledger.attempts[len(rows)]['start']
        for a in c.ledger.attempts[len(rows):]:
            if a['logical']==failed[0]['logical']:a['attempt']+=2
        c.ledger.waits=led['waits']+[[led['end'],gap_end]]+c.ledger.waits
        c.ledger.start=led['start']
        c.ledger.attempts[:len(rows)]=led['attempts']
        tr['resumed_prefix']=dict(count=len(rows),failed_http429=2,original=x.sha((d/'attempt.json').read_bytes()))
        for i in range(len(rows)//2):
            tr['dispatches'][i]['seconds']=rows[i*2+1]['end']-rows[i*2+1]['start']
        return tr
    try:
        t,l,responses=b.execute(ctx,env,initial,resume,replay,book=book)
    except Exception as exc:
        if hasattr(exc,'record') and len(exc.record['ledger']['attempts'])>len(rows):
            x.save(d/'attempt_continuation.json',exc.record)
        raise
    target.mkdir()
    x.save(target/'attempt.json',dict(ledger=b.asdict(l),responses=responses))
    x.save(target/'trace.json',t)
    x.save(target/'metrics.json',dict(**l.metrics(b.prices()),observed_usd=b.billed(l)))
    x.save(target/'locked.json',{p.name:x.sha(p.read_bytes()) for p in target.glob('*.json')})
    return b.locked(target)

def main():
    prepared,proto=x.cli.preflight('skill')
    with (OUT/'writer.lock').open('a+b') as f:
        f.seek(0)
        msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        assert proto==x.read(OUT/'protocol.json')
        book=x.learn.load_book('select',prepared)
        x.cli.bind('test_policy',dict(selection=x.learn.fingerprint(OUT/'select/locked.json')))
        batch=cohort.cohort()
        assert len(batch)==242
        bill=x.Billing(1.)
        with cohort.environment(service=service) as catalog:
            def task(uid):
                local.uid=uid
                initial=b.episode.public(batch[uid],catalog)
                with b.episode.LOCK:
                    env=b.episode.Environment(int(uid[1]),initial)
                if uid in offline:
                    recover(uid,env,initial,book,bill)
                    print(uid,'recovered',flush=True)
                else:x.unit(OUT/'test'/uid,b.make_context(b.SKILL,uid),env,initial,bill,book=book)
            todo=[uid for uid in sorted(batch) if not (OUT/'test'/uid).exists()]
            assert not todo

            for uid in sorted(offline):
                try:task(uid)
                except Exception as exc: print(uid,'pending',type(exc).__name__,str(exc)[:80],flush=True)
if __name__=='__main__':main()
