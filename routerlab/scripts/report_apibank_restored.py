"""Combine the independently locked 164 + 78 ETP cohorts."""
from pathlib import Path
from collections import Counter
import csv
from run_apibank_restored import OUT,OLD,MODES,base,cohort,original,check_protocol,read,save,digest

AUD=OUT/'audit'
REPORT=base.pilot.BASE.parent/'output/apibank_etp242'
def table(name,rows):
    with (REPORT/name).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

def report():
    check_protocol()
    REPORT.mkdir(exist_ok=True,parents=True)
    source=read(cohort.MANIFEST)
    rows=original()
    for row in rows:
        row['secondary']='validated-v1'
        row['etp']=int(row['etp'])
        row['usd']=float(row['usd'])
    locked=read(AUD/'locked.json')
    checked=read(AUD/'checked.json')
    assert len(locked)==len(checked)==312
    decisions={}
    for line in (AUD/'review.tsv').read_text(encoding='utf8').splitlines():
        if not line.strip():continue
        ids,passed,why=line.split(' ',2)
        yes,no=why.split(' | ')
        assert passed=='-' or set(passed)<=set('sfrj')
        for token in ids.split(','):
            i=int(token)
            assert i not in decisions
            decisions[i]=(passed,yes,no)
    assert set(decisions)=={int(r['episode'][3:]) for r in checked}
    decisions_by_id={}
    for r in checked:
        ep,m=r['episode'],r['mode']
        key=m+'/'+ep
        assert locked[key][:12]==r['id'] and locked[key]==digest((OUT/(key+'.json')).read_bytes())
        passed,yes,no=decisions[int(ep[3:])]
        value=int(m[0] in passed)
        assert r['etp'] in (None,value),key
        r['etp']=value
        r['reason']=yes if value else no
        assert r['reason']!='-'
        decisions_by_id[r['id']]=[value,r['reason']]
        rows.append(r)
    base.freeze(AUD/'decisions.json',decisions_by_id)
    full={**read(OLD/'audit/locked.json'),**locked}
    assert len(full)==len(rows)==len(set(r['id'] for r in rows))==968
    pairs={ep:dict(episode=ep) for ep in sorted(source)}
    for r in rows:
        ep=r['episode']
        r['origin']=source[ep]['origin']
        r['trace_sha256']=full[r['mode']+'/'+ep]
        pairs[ep][r['mode']]=r['etp']
    assert len(pairs)==242 and all(set(t)=={'episode',*MODES} for t in pairs.values())
    totals=[]
    for m in MODES:
        part=[r for r in rows if r['mode']==m]
        added=[r for r in part if r['origin']!='original']
        assert len(part)==242 and len(added)==78
        passed=sum(r['etp'] for r in part)
        totals.append(dict(mode=m,new_runs=len(added),new_passed=sum(r['etp'] for r in added),
                           passed=passed,n=len(part),etp_pct=round(passed*100/len(part),2),
                           new_usd=sum(r['usd'] for r in added),all_usd=sum(r['usd'] for r in part),
                           generations=sum(int(r['generations']) for r in part)))
    meter=read(OUT/'meter.json')
    assert meter['inflight']==0 and meter['cost']<=.5 and meter['latest']>=.16
    assert abs(meter['cost']-sum(x['new_usd'] for x in totals))<1e-7
    table('etp_audit.csv',rows)
    table('paired.csv',list(pairs.values()))
    table('summary.csv',totals)
    save(REPORT/'locked.json',full)
    save(REPORT/'summary.json',dict(methods=totals,meter=meter,origins=Counter(r['origin'] for r in source.values())))
    for t in totals:print(t)
if __name__=='__main__': report()
