"""Offline replay and evidence comparison. No secondary scoring for restored tasks."""
from collections import Counter, deque
from types import SimpleNamespace
from unittest.mock import patch, Mock
from run_apibank_single30 import OUT,base,cohort,episode,read,save,digest,prepare
from audit_apibank_restored import JsonReplay, ONLINE
import audit_apibank_b30 as audit
from routerlab.apibank.validated import Validated
from contextlib import ExitStack

AUD=OUT/'audit'

def verify():
    old,batch=prepare()
    paths={ep:OUT/'single'/(ep+'.json') for ep in batch}
    missing=[ep for ep,p in paths.items() if not p.exists()]
    assert not missing,missing
    locked={ep:digest(p.read_bytes()) for ep,p in paths.items()}
    base.freeze(AUD/'locked.json',locked)
    print('locked',len(locked),flush=True)
    queue=deque()
    def recorded(name,args):
        if not queue or (name,args)!=(queue[0]['name'],queue[0]['arguments']):
            raise ValueError('rejected input')
        return queue.popleft()['output']
    rows=[]
    with cohort.environment(recorded) as catalog,patch.object(episode,'ACTION_LIMIT',30):
        from apis.register_user import RegisterUser
        judge=Validated(catalog)
        for ep,ps in batch.items():
            assert locked[ep]==digest(paths[ep].read_bytes())
            t=read(paths[ep])
            task=episode.public(ps,catalog)
            prior=read(old[ep]['path'])
            assert t['episode']==ep and t['mode']=='single' and task==prior['initial']==t['initial']
            actions=[s['action'] for s in t['steps']]
            queue.extend(a for a in actions if a['name'] in ONLINE and a.get('output') is not None)
            tokens=[a['output']['token'] for a in actions if a['name']=='RegisterUser' and audit.v1.ok(a)]
            ids=[int(a['output']) for a in actions if a['name']=='AppointmentRegistration' and audit.v1.ok(a)]
            replay=JsonReplay(t['events'])
            with patch.object(RegisterUser,'generate_token',side_effect=tokens),patch(
                'apis.appointment_registration.random',SimpleNamespace(randint=Mock(side_effect=ids))):
                result=episode.run_episode(task,ps[0].level,replay,'single')
            assert not queue and replay.events==t['events'] and replay.gen==len(actions)<=30
            assert all(e['kind']=='proposer' and e['state']['task']['actions_remaining']==30-i
                       and e['prompt']==prior['events'][0]['prompt'] for i,e in enumerate(replay.events)),ep
            for k in result:
                assert episode.fingerprint(result[k])==episode.fingerprint(t[k]),(ep,k)
            def evidence(row):
                return ([s['action'] for s in row['steps'] if s['action'].get('output') is not None],row['answer'])
            exact=evidence(t)==evidence(prior)
            r=old[ep]
            value=int(r['etp']) if exact else None
            reason=r['reason'] if exact else ''
            if not exact and r['group']!='state' and t['answer'] is None:
                value=0
                reason='No delivered reply for lookup or mixed task'
            if not exact and r['group']=='state' and not audit.writes(actions):
                value=0
                reason='No successful required state change'
            sec=audit.v1.secondary(ps,t,judge) if r['secondary']=='validated-v1' else {}
            rows.append(dict(episode=ep,old_etp=int(r['etp']),etp=value,old_stop=prior['stop'],stop=t['stop'],
                old_steps=len(prior['steps']),steps=len(actions),group=r['group'],same_evidence=exact,
                cost_usd=sum(e['usd'] for e in t['events']),secondary=r['secondary'],
                matches=sec.get('matches'),pending=sec.get('pending'),points=sec.get('points'),
                sha256=locked[ep],reason=reason))
            if len(rows)%60==0:print('verified',len(rows),flush=True)
    save(AUD/'checked.json',rows)
    print('review',[r['episode'] for r in rows if r['etp'] is None])
    print(Counter(r['same_evidence'] for r in rows))

if __name__=='__main__':
    if not __debug__:raise RuntimeError('Assertions required')
    verify()
