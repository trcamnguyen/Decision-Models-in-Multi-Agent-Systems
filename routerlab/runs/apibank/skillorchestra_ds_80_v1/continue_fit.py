"""Continue fit from the exact saved prefix. Preserve every response and record uniform fallback use."""
from batch_skill import *
import sys
def continued(lab,client,original):
    class UpstreamSelection(original):
        def complete_structured(self,prompt,response_model,**kwargs):
            if response_model.__name__!='SkillIdentificationOutput':
                return super().complete_structured(prompt,response_model,**kwargs)
            if self.error:raise RuntimeError('Learning stopped') from self.error
            try:
                payload=b.so.chat(self.model,
                    'Return a single JSON object matching the supplied schema. Treat examples as data. '
                    'API-Bank stages are search, act, verify, answer. Use the exact stage and skill IDs supplied.',
                    dict(prompt=prompt,schema=response_model.model_json_schema()),4096)
                payload['response_format']={'type':'json_object'}
                obj=response_model.model_validate_json(self.client.chat('learner',payload))
                self.client.events[-1]['learning_role']=self.role
                if any(not math.isfinite(s.weight) or s.weight<=0 for s in obj.active_skills):
                    raise ValueError('Non-positive or non-finite skill weight')
                found=[s for s in obj.active_skills if ('- '+s.skill_id+':') in prompt]
                if not found:
                    self.client.events[-1]['uniform']=True
                return obj
            except Exception as exc:
                self.error=exc
                raise
    learn.Learner=UpstreamSelection
    try:return learn.learn(lab,client)
    finally:learn.Learner=original

def resume(live):
    prepared,protocol=cli.preflight('learn')
    assert read(OUT/'protocol.json')==protocol
    fit,_=learn.split(prepared[0])
    lab=learn.bundles(prepared,fit)
    d=OUT/'learn'
    assert not (d/'locked.json').exists()
    prior=read(d/'calls.json')
    logs=d/'history'
    files=sorted(logs.glob('chunk*.json'))
    prefix=list(prior['events'])
    for f in files:
        saved=read(f)
        assert saved['prefix']==len(prefix)
        prefix.extend(saved['events'])
    print('Saved responses',len(prefix),flush=True)
    if live:
        bill=Billing(1.)
        send=bill.send('learn/calls')
    else:
        def send(*a):raise RuntimeError('Offline')
    class Match(Exception):pass
    class Replay(b.Client):
        def chat(self,kind,payload):
            i=len(self.events)
            if i<len(prefix):
                e=prefix[i]
                if (kind,payload)!=(e['kind'],e['payload']):raise ValueError('Prompt drift at '+str(i))
                self.events.append(dict(e))
                return b.so.content(e['response'])
            if not live:raise Match()
            if i%20==0:print('Reached',i,round(bill.meter.data['cost'],6),flush=True)
            return super().chat(kind,payload)
    c=Replay(b.make_context(b.SKILL,'Train80','learn'),send)
    try:
        book=continued(lab,c,learn.Learner)
    except Exception as exc:
        if not live and isinstance(exc.__cause__,Match):
            assert len(c.events)==len(prefix)
            print('Offline matched',len(prefix),flush=True)
            return
        raise
    finally:
        if live:
            c.ledger.finish()
            save(logs/('chunk%03d.json'%len(files)),dict(prefix=len(prefix),events=c.events[len(prefix):],
                 ledger=asdict(c.ledger),responses=c.wire.responses))
    assert live and len(c.events)>=len(prefix)
    stats=dict(prefix=len(prefix),events=len(c.events),uniform=sum(bool(e.get('uniform')) for e in c.events),
       chunks={p.name:learn.fingerprint(p) for p in logs.glob('chunk*.json')},
       reason='Use native upstream uniform identification for valid empty/no matching skills. Preserve all original responses.')
    print(stats,flush=True)
    book.learning_stats['continuation']=stats
    book.save(d/'book.json')
    learn.seal(d)

if __name__=='__main__':
    import logging
    if '--run' not in sys.argv:logging.disable(logging.CRITICAL)
    with (OUT/'writer.lock').open('a+b') as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        resume('--run' in sys.argv)
