"""Verify online trajectories from recorded responses only. Never contacts a provider."""
from run_apibank_b30 import (ROOT,OUT,OLD,MODES,MODEL,cohort,freeze,native,episode,
                             etp30,read,save,digest,pilot)
import audit_apibank_etp as v1
from routerlab.apibank.validated import Validated,gold_call
from unittest.mock import patch, Mock
from collections import Counter
from pathlib import Path
import csv,sys

AUD=OUT/'audit'
READS=v1.READS|{'ImageCaption','SpeechRecognition','Wiki'}
MIXED={10,187,205,206,207,208,212,223,224,231,232,233,265}

class Replay:
    def __init__(self,events):
        self.recorded=events
        self.events=[]
        self.gen=0
    def pop(self,kind,state):
        e=self.recorded[len(self.events)]
        assert kind==e['kind'] and episode.EpisodeBackend.adapt(state)==e['state']
        self.events.append(e)
        return e
    def generate(self,role,prompt,state):
        e=self.pop(role,state)
        assert e['model']==(pilot.REVIEWER if role=='review' else pilot.EXPERT)
        self.gen+=1
        return e['raw']
    def decide(self,contract,state):
        e=self.pop(contract.name,state)
        assert e['model'].split('-202')[0]==MODEL
        return e['choice']

def successful(actions):
    return [a for a in actions if v1.ok(a) and a['name']!='Finish']
def writes(actions):
    return [a for a in successful(actions) if a['name'] not in READS or a.get('before')!=a.get('after')]
def effect(a,b):
    if a['name']!=b['name']:return False
    if a['name']=='AppointmentRegistration':
        return a['arguments']==b['arguments'] and a['before']!=a['after'] and len(str(a['output']))==8
    return v1.equivalent_effect(a,b)

def verify(ep,mode,row,ps,initial):
    assert row['episode']==ep and row['mode']==mode and row['initial']==initial
    replay=Replay(row['events'])
    tokens=[s['action']['output']['token'] for s in row['steps'] if s['action']['name']=='RegisterUser' and v1.ok(s['action'])]
    ids=[int(s['action']['output']) for s in row['steps'] if s['action']['name']=='AppointmentRegistration' and v1.ok(s['action'])]
    from apis.register_user import RegisterUser
    from types import SimpleNamespace
    with patch.object(RegisterUser,'generate_token',side_effect=tokens),patch('apis.appointment_registration.random',SimpleNamespace(randint=Mock(side_effect=ids))):
        result=etp30.run_episode(initial,ps[0].level,replay,mode)
    assert replay.events==row['events']
    assert replay.gen<=dict(single=10,fixed=20).get(mode,30)
    for k in result:
        assert episode.fingerprint(result[k])==episode.fingerprint(row[k]),(ep,mode,k)
    return replay.gen

def audit(partial):
    batches=[cohort(part) for part in ['pilot','extension']]
    batch={ep:ps for b,_ in batches for ep,ps in b.items()}
    proof={ep:r for _,b in batches for ep,r in b.items()}
    assert len(batch)==164
    proto=read(OUT/'protocol.json')
    assert proto['policy']==digest(Path(etp30.__file__).read_bytes())
    assert proto['runner']==digest(Path(pilot.BASE/'scripts/run_apibank_b30.py').read_bytes())
    paths={(m,ep):(OLD if ep in batches[0][0] and m in MODES[:2] else OUT)/m/(ep+'.json') for ep in batch for m in MODES}
    locked={m+'/'+ep:digest(p.read_bytes()) for (m,ep),p in paths.items() if p.exists()}
    if not partial:
        assert len(locked)==len(paths)
        freeze(AUD/'locked.json',locked)
    print('locked',len(locked),flush=True)
    with (OLD/'audit/etp_audit.csv').open(encoding='utf-8-sig') as f:
        prior={r['id']:r for r in csv.DictReader(f)}
    rows=[]
    with native(ROOT) as (catalog,_):
        judge=Validated(catalog)
        for ep,ps in batch.items():
            if partial and ep in batches[0][0] and '--new' in sys.argv:continue
            initial=episode.public(ps,catalog)
            assert episode.fingerprint(initial)==proof[ep]['public_sha']
            env=episode.Environment(ps[0].level,initial)
            ref=[env.act(gold_call(p)) for p in ps]
            assert len(successful(ref))==len(ps)
            expected=writes(ref)
            group='mixed' if int(ep[3:]) in MIXED else ('state' if expected else 'lookup')
            for mode in MODES:
                path=paths[mode,ep]
                sha=locked.get(mode+'/'+ep)
                if not sha:continue
                assert digest(path.read_bytes())==sha
                row=read(path)
                gen=verify(ep,mode,row,ps,initial)
                short=sha[:12]
                actual=[s['action'] for s in row['steps']]
                done=writes(actual)
                inherited=OLD in path.parents
                evidence='review'
                etp=None
                if inherited:
                    assert prior[short]['episode']==ep and prior[short]['mode']==mode
                    evidence='pilot: '+prior[short]['reason']
                    etp=int(prior[short]['etp'])
                elif len(expected)!=len(done):
                    evidence='write_count'
                    etp=0
                elif any(not effect(a,b) for a,b in zip(done,expected)):
                    evidence='review_effect'
                elif group=='state':
                    evidence='verified_effect'
                    etp=1
                elif not row['answer']:
                    evidence='no_reply'
                    etp=0
                elif not any(a['name'] not in ('GetUserToken','ToolSearcher') for a in successful(actual)) and int(ep[3:]) not in [14,19]:
                    evidence='no_source'
                    etp=0
                item=dict(id=short,mode=mode,episode=ep,group=group,inherited=inherited,stop=row['stop'],
                          actions=len(actual),generations=gen,requests=len(row['events']),
                          usd=sum(e['usd'] for e in row['events']),evidence=evidence,etp=etp,**v1.secondary(ps,row,judge))
                rows.append(item)
                save(AUD/'verified'/(short+'.json'),item)
            if len(rows)%40==0:print(len(rows),flush=True)
    print(Counter(r['evidence'] for r in rows if r['etp'] is None))
    save(AUD/(('extension_partial.json' if '--new' in sys.argv else 'partial.json') if partial else 'checked.json'),rows)

if __name__=='__main__':audit('--partial' in sys.argv)
