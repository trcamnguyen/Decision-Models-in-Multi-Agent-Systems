"""Offline checks for restored API-Bank ETP traces. No secondary scoring or web calls."""
import argparse
import csv
from unittest.mock import patch
from collections import Counter, deque
from pathlib import Path
from run_apibank_restored import OUT, OLD, MODES, base, cohort, original, check_protocol, read, save, digest, episode
import audit_apibank_b30 as audit
from routerlab.apibank.validated import ONLINE

AUD=OUT/'audit'

class JsonReplay(audit.Replay):
    """Compare exactly the JSON state sent over the wire, including coordinate arrays."""
    def pop(self,kind,state):
        e=self.recorded[len(self.events)]
        actual=episode.EpisodeBackend.adapt(state)
        assert kind==e['kind'] and episode.fingerprint(actual)==episode.fingerprint(e['state']), (kind,len(self.events))
        self.events.append(e)
        return e

def verify(partial=False):
    check_protocol()
    prior=original()
    batch=cohort.cohort(restored_only=True)
    assert len(batch)==78 and len(prior)==656
    hashes={r['mode']+'/'+r['episode']:r['id'] for r in prior}
    paths={m+'/'+ep:OUT/m/(ep+'.json') for ep in batch for m in MODES}
    locked={k:digest(p.read_bytes()) for k,p in paths.items() if p.exists()}
    assert not set(hashes)&set(locked)
    if not partial:
        assert len(locked)==len(paths),sorted(set(paths)-set(locked))
        base.freeze(AUD/'locked.json',locked)
    print('original',len(prior),'additional',len(locked),'pending',len(paths)-len(locked),flush=True)
    if not locked:return
    protocol=read(OUT/('protocol_'+cohort.MANIFEST.stem+'.json'))
    for field,src in [('adapter',cohort.__file__),('service_adapter',cohort.prior.__file__),
                      ('manifest',cohort.MANIFEST),('base',OLD/'protocol.json'),
                      ('runner',Path(__file__).with_name('run_apibank_restored.py'))]:
        assert digest(Path(src).read_bytes())==protocol[field],field
    queue=deque()
    def recorded(name,args):
        if not queue or (name,args)!=(queue[0]['name'],queue[0]['arguments']):
            # The adapter erases arguments when a service rejects them. Replay
            # that response as an error. Verification still compares all steps.
            raise ValueError('rejected input')
        a=queue.popleft()
        assert name==a['name'] and args==a['arguments']
        if a.get('exception'):raise ValueError('prior service argument error')
        return a['output']
    rows=[]
    with cohort.environment(recorded) as catalog, patch.object(audit,'Replay',JsonReplay):
        for key,sha in locked.items():
            m,ep=key.split('/')
            ps=batch[ep]
            assert digest(paths[key].read_bytes())==sha
            trace=read(paths[key])
            task=episode.public(ps,catalog)
            assert episode.fingerprint(task)==read(OUT/'inputs'/(ep+'.json'))['public_sha']
            queue.extend(s['action'] for s in trace['steps'] if s['action']['name'] in ONLINE
                         and s['action'].get('output') is not None)
            try:
                n=audit.verify(ep,m,trace,ps,task)
            except Exception:
                print('Replay mismatch',key,flush=True)
                raise
            assert not queue
            ev=cohort.restored_evidence(ps,trace)
            rows.append(dict(id=sha[:12],episode=ep,mode=m,group=ev['group'],inherited=False,stop=trace['stop'],
                             actions=len(trace['steps']),generations=n,requests=len(trace['events']),
                             usd=sum(e['usd'] for e in trace['events']),evidence=ev['evidence'],etp=ev['etp'],
                             reason=ev['evidence'],secondary='NA'))
    save(AUD/('partial.json' if partial else 'checked.json'),rows)
    print(Counter(r['evidence'] for r in rows))

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--partial',action='store_true')
    if not __debug__:raise RuntimeError('Python assertions required')
    verify(parser.parse_args().partial)
