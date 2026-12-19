"""Summarize only complete, locked trajectories after offline adjudication."""
from audit_apibank_b30 import AUD,OUT,OLD,MODES,read,save,digest,v1
from collections import Counter
from itertools import combinations

def report():
    rows=read(AUD/'checked.json')
    decisions=read(AUD/'decisions.json')
    locked=read(AUD/'locked.json')
    assert len({r["id"] for r in rows})==len(locked)==656
    assert set(decisions)=={r['id'] for r in rows if r['etp'] is None}
    assert {k[:12] for k in locked.values()}=={r['id'] for r in rows}
    totals=[]
    paired={}
    for r in rows:
        key=r['mode']+'/'+r['episode']
        path=(OLD if r['inherited'] else OUT)/(key+'.json')
        assert digest(path.read_bytes())==locked[key] and locked[key][:12]==r['id']
        if r['etp'] is None:
            r['etp'],r['reason']=decisions[r['id']]
        else:
            r['reason']=r['evidence']
        assert r['etp'] in [0,1]
        paired.setdefault(r['episode'],{'episode':r['episode']})[r['mode']]=r['etp']
    assert len(paired)==164 and all(set(v)==set(MODES)|{'episode'} for v in paired.values())
    for mode in MODES:
        part=[r for r in rows if r['mode']==mode]
        def total(k):return sum(r[k] for r in part)
        fresh=[r for r in part if not r['inherited']]
        totals.append(dict(mode=mode,n=len(part),new=len(fresh),passed=total('etp'),etp_pct=round(total('etp')*100/len(part),2),
                           matched=total('matches'),positions=total('points'),pending_secondary=total('pending'),
                           generations=total('generations'),requests=total('requests'),cap=sum(r['stop']=='generation_limit' for r in part),
                           new_usd=sum(r['usd'] for r in fresh),total_usd=total('usd')))
    meter=read(OUT/'meter.json')
    errors=[read(p) for p in (OUT/'errors').glob('*.json')]
    failed_usd=sum((e.get('usd') or 0) for t in errors for e in t['events'])
    costs=dict(new_usd=sum(r['new_usd'] for r in totals),failed_usd=failed_usd,
               billed_by_meter=meter['cost'],account_delta=meter['initial']-meter['latest'],
               balance=meter['latest'],attempts=meter['requests'],unknown=meter['unknown'])
    assert meter['inflight']==0 and meter['cost']<=1.20 and meter['latest']>=0.16
    v1.table(AUD/'etp_audit.csv',rows)
    v1.table(AUD/'summary.csv',totals)
    v1.table(AUD/'paired.csv',list(paired.values()))
    pairs=[]
    for a,b in combinations(MODES,2):
        x=Counter((r[a],r[b]) for r in paired.values())
        pairs.append(dict(left=a,right=b,only_left=x[1,0],only_right=x[0,1],both_pass=x[1,1],both_fail=x[0,0]))
    save(AUD/'summary.json',dict(methods=totals,costs=costs,pairs=pairs))
    for item in totals:print(item)
    print(costs,pairs[-1])
if __name__=='__main__':report()
