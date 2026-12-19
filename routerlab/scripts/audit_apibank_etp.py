"""Lock completed episodes, replay every released action, then evaluate separately."""
import argparse
import csv
import json
from pathlib import Path
from collections import Counter
from statistics import mean
from unittest.mock import patch
from contextlib import nullcontext
from run_apibank_etp import OUT, MODES, ROOT, protocol, groups, selected, public, fingerprint
from routerlab.apibank.data import read, save,digest
from routerlab.apibank.episode import Environment
from routerlab.apibank.native import native
from routerlab.apibank.validated import gold_call,Validated

AUD=OUT/'audit'
READS={'ToolSearcher','GetUserToken','AccountInfo','Calculator','QueryScene','QueryStock','QueryBalance',
       'QueryHealthData','QueryMeeting','QueryAlarm','QueryReminder','EmergencyKnowledge','SymptomSearch',
       'SearchEngine','Geocoding','GetWeatherForCoordinates','ClothingRecommendation','UserMoviePreferences',
       'UserWatchedMovies','MovieRecommendations','UserPosts','LikeCount','CheckToken','TravelStatus',
       'NearbyRestaurants','OrganizationMembers','FlightSearch','HotelAvailability','GetOccupationSalary',
       'TaxCalculator','QueryRegistration','QueryHistoryToday','DocumentQA','QueryAgenda'}
LEDGER={'EmailReminder','PlayMusic','SendEmail'}
def ok(a):
    return a.get('exception') is None and a.get('output') is not None
def writes(actions):
    return [a for a in actions if ok(a) and (a['name'] not in READS or a.get('before')!=a.get('after'))]
def kind(ps):
    i=int(ps[0].episode[3:])
    if i==10:return 'mixed'
    return 'state' if any(p.target['api_name'] not in READS for p in ps) else 'lookup'

def check(row,ps,catalog):
    ep=ps[0].episode
    initial=public(ps,catalog)
    assert row['episode']==ep and initial==row['initial']
    level=ps[0].level
    env=Environment(level,initial)
    events=row['events']
    end=0
    for s in row['steps']:
        start,stop=s['event_range']
        assert start==end and start<stop<=len(events)
        end=stop
        view=env.view()
        assert all(e['state']['task']==view for e in events[start:stop]),ep
        assert env.answer is None
        a=s['action']
        ctx=nullcontext()
        if a['name']=='RegisterUser' and ok(a):
            token=a['output']['token']
            assert isinstance(token,str) and len(token)==18
            ctx=patch.object(env.manager.init_tool('RegisterUser'),'generate_token',return_value=token)
        with ctx:
            actual=env.act(s['prediction']['call'])
        assert fingerprint(actual)==fingerprint(a),(ep,a['name'],[k for k in a if actual.get(k)!=a[k]])
    assert end==len(events) and env.answer==row['answer']
    return [s['action'] for s in row['steps'] if s['action']['name']!='Finish']

def equivalent_effect(a,ref):
    if a['name']!=ref['name']:return False
    if a['name']=='RegisterUser':
        return a['arguments']==ref['arguments'] and a['before']!=a['after'] and bool(a['output']['token'])
    if a['name']=='PlayMusic':return a['output']==ref['output']
    if a['name'] in LEDGER:return False
    if a['name']=='ForgotPassword' and a['output']!='success':
        return a['arguments']==ref['arguments'] and a['output']==ref['output']
    return a.get('after') is not None and a['after']==ref['after'] and a['before']!=a['after']

def evidence(ps,actual,reference,answer):
    expected=writes(reference)
    done=writes(actual)
    change_ok=len(done)==len(expected)
    left=list(done)
    for ref in expected:
        for a in left:
            if equivalent_effect(a,ref):
                left.remove(a)
                break
        else:change_ok=False
    category=kind(ps)
    if done and not change_ok:return 'review_effect'
    if expected and not done:return 'missing_effect'
    if category=='state':return 'verified_effect'
    if not answer:return 'no_reply'
    if not any(ok(a) and a['name'] not in {'ToolSearcher','GetUserToken'} for a in actual) and int(ps[0].episode[3:]) not in (14,19):
        return 'no_source'
    return 'review_reply'

def secondary(ps,row,judge):
    calls=[s['prediction']['call'] for s in row['steps'] if s['action']['name']!='Finish']
    reasons=[]
    for j,p in enumerate(ps):
        if j>=len(calls):
            reasons.append('missing_position')
        else:
            reasons.append(judge(p,calls[j])['reason'])
    return dict(matches=reasons.count('pass'),pending=reasons.count('needs_review'),points=len(ps),
                extra=max(0,len(calls)-len(ps)),reasons=reasons)

def table(path,rows):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,list(rows[0]))
        w.writeheader()
        w.writerows(rows)

def collect_audit(partial=False):
    batch=selected(groups())
    proof=read(OUT/'preflight.json')
    assert proof['protocol']==protocol()
    paths={(mode,ep):OUT/mode/(ep+'.json') for ep in batch for mode in MODES}
    locked={f'{mode}/{ep}':digest(p.read_bytes()) for (mode,ep),p in paths.items() if p.exists()}
    if not partial:assert len(locked)==len(paths)
    lock=AUD/'locked.json'
    if lock.exists():assert read(lock)==locked
    elif not partial:save(lock,locked)
    AUD.mkdir(parents=True,exist_ok=True)
    rows=[]
    with native(ROOT) as (catalog,_):
        judge=Validated(catalog)
        for ep,ps in batch.items():
            initial=public(ps,catalog)
            assert fingerprint(initial)==proof['tasks'][ep]['public_sha']
            env=Environment(ps[0].level,initial)
            reference=[env.act(gold_call(p)) for p in ps]
            for mode in MODES:
                key=f'{mode}/{ep}'
                if key not in locked:continue
                path=paths[mode,ep]
                assert digest(path.read_bytes())==locked[key]
                row=read(path)
                assert row['mode']==mode
                blind=locked[key][:12]
                cache=AUD/'checked'/(blind+'.json')
                script=digest(Path(__file__).read_bytes())
                if cache.exists() and read(cache)['script']==script:
                    data=read(cache)
                else:
                    acts=check(row,ps,catalog)
                    status=evidence(ps,acts,reference,row['answer'])
                    sec=secondary(ps,row,judge)
                    data=dict(script=script,id=blind,mode=mode,episode=ep,level=ps[0].level,group=kind(ps),
                              evidence=status,stop=row['stop'],calls=len(acts),seconds=row['seconds'],
                              requests=len(row['events']),usd=sum(e['usd'] for e in row['events']),
                              **sec)
                    save(cache,data)
                rows.append(data)
            if len(rows)%40==0:print('checked',len(rows),flush=True)
    assert len({r['id'] for r in rows})==len(rows)
    print(len(rows),Counter(r['evidence'] for r in rows))
    save(AUD/('partial.json' if partial else 'checked.json'),rows)

def finalize():
    locked=read(AUD/'locked.json')
    rows=read(AUD/'checked.json')
    assert len(rows)==len(locked)==312
    decisions=read(AUD/'decisions.json')
    for r in rows:
        key=r['mode']+'/'+r['episode']
        assert locked[key]==digest((OUT/(key+'.json')).read_bytes()) and locked[key][:12]==r['id']
        tag=r['evidence']
        if r['id'] in decisions:
            label,reason=decisions[r['id']]
            assert type(label)==bool and reason
        else:
            assert tag in ('verified_effect','missing_effect','no_source','no_reply'),r['id']
            label=tag=='verified_effect'
            reason={'verified_effect':'Confirmed requested change or playback, no extra write',
                    'missing_effect':'Required action did not succeed',
                    'no_source':'No successful source for the requested information',
                    'no_reply':'No delivered answer'}[tag]
        r.update(etp=int(label),reason=reason)
        r.pop('script')
    table(AUD/'etp_audit.csv',rows)
    report={}
    for m in MODES:
        part=[r for r in rows if r['mode']==m]
        assert len(set(r['episode'] for r in part))==len(part)==78
        stats={}
        for field in ['group','level']:
            stats[field]={}
            for v in sorted(set(r[field] for r in part)):
                sub=[r for r in part if r[field]==v]
                stats[field][v]=[sum(r['etp'] for r in sub),len(sub)]
        def total(k):return sum(r[k] for r in part)
        metrics=dict(etp=total('etp'),tasks=len(part),rate=total('etp')/len(part),matches=total('matches'),
                     pending=total('pending'),points=total('points'),extra=total('extra'),
                     lower=total('matches')/total('points'),upper=(total('matches')+total('pending'))/total('points'),
                     seconds=mean(r['seconds'] for r in part),usd=total('usd'),requests=total('requests'),
                     mean_actions=total('calls')/len(part),termination=Counter(r['stop'] for r in part),**stats)
        report[m]=metrics
    paired=[]
    for ep in sorted(set(r['episode'] for r in rows)):
        part=[r for r in rows if r['episode']==ep]
        paired.append(dict(episode=ep,group=part[0]['group'],**{r['mode']:r['etp'] for r in part}))
    for m in MODES:
        report[m]['vs_single']=dict(wins=sum(r[m]>r['single'] for r in paired),
                                    losses=sum(r[m]<r['single'] for r in paired))
    table(AUD/'paired.csv',paired)
    save(AUD/'summary.json',report)
    for m in MODES:print(m,report[m])

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--partial',action='store_true')
    ap.add_argument('--finalize',action='store_true')
    args=ap.parse_args()
    if args.finalize:finalize()
    else:collect_audit(args.partial)
