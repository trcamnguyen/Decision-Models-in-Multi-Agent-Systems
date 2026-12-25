"""Continue interrupted API-Bank test without repeating inference."""
import time,json,msvcrt,threading
import batch_skill as x
import apibank_etp242 as cohort
b=x.b
OUT=x.OUT
offline={f'L1-{i}' for i in range(307,311)}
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
    rows=led['attempts']
    assert old['error']=='ServiceError' and led['failed'] and led['context']==ctx
    assert len(rows)==len(old['responses'])==len(old['events']) and all(r['used'] for r in rows)
    assert led['end']<=time.monotonic() and not led['waits']
    journal=[json.loads(line) for line in (OUT/'journal/test'/(uid+'.jsonl')).read_bytes().splitlines()]
    assert len(journal)==len(rows) and [r['response'] for r in journal]==old['responses']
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
        return send(url,body,headers,timeout)
    def replay(env,initial,c,**kwargs):
        tr=x.recorded_policy(env,initial,c,**kwargs)
        assert index==len(rows) and c.events[:index]==old['events']
        for a,r in zip(c.ledger.attempts,rows):
            assert a['request_id']==r['request_id'] and a['billed']==r['billed']
        gap_end=c.ledger.attempts[index-1]['end']
        c.ledger.waits.append([led['end'],gap_end])
        c.ledger.start=led['start']
        c.ledger.attempts[:index]=rows
        tr['resumed_prefix']=dict(count=index,original=x.sha((d/'attempt.json').read_bytes()))
        if tr['dispatches'] and index==2:tr['dispatches'][0]['seconds']=rows[1]['end']-rows[1]['start']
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
            assert not set(todo)&offline
            x.parallel(todo,task,bill)
            for uid in sorted(offline):
                try:task(uid)
                except cohort.prior.ServiceError:print(uid,'Translate still unavailable',flush=True)
if __name__=='__main__':main()
