"""Check the additive 15-cell series and publish only full-cohort scores."""
from collections import Counter
import json
from audit_bank_series import REPORT,OUT,ARMS,rows,save_csv,data,queue,folder

def main():
    meter=data.read(OUT/'meter.json')
    assert not meter['pending'] and meter['cost']+meter['unknown']*.006<=13.20
    assert meter['latest']>=.16
    items=queue()
    interrupted=[json.loads(s) for s in (OUT/'interrupted.jsonl').read_bytes().splitlines()]
    assert all(x in items for x in interrupted)
    meta={}
    totals=Counter()
    reasons=Counter()
    for ctx in items:
        d=folder(ctx)
        if (d/'recovered/locked.json').exists():
            orig=data.read(d/'attempt.json')
            reasons[orig['exception'][2]]+=1
            d=d/'recovered'
        assert (d/'locked.json').exists(),d
        key=tuple(ctx[k] for k in ('benchmark','method','router','task'))
        meta[key]=data.read(d/'locked.json')['trace.json']
    result=[]
    for p in ('strict','etp'):
        details=rows(REPORT/(p+'_units.csv'))
        for row in details:
            assert meta.pop(tuple(row[k] for k in ('benchmark','method','router','task')))==row['sha']
            assert row['quality'] in ('0','1')
            for k in ('recovered','requests','unknown','retries'):
                totals[k]+=int(row[k])
            totals['actual_known']+=float(row['actual_known'])
        summary=rows(REPORT/(p+'_summary.csv'))
        for row in summary:
            m,r=row['method'],row['router']
            assert row['locked']==row['expected']==row['scored']
            matches=[x for x in details if (x['method'],x['router'])==(m,r)]
            assert sum(int(x['quality']) for x in matches)==int(row['passed'])
            result.append(dict(**row,latency_n=sum(bool(x['seconds']) for x in matches),
                        normalized_usd_n=sum(bool(x['usd']) for x in matches),
                        restarted=sum((x['benchmark'],x['method'],x['router'])==(p,m,r) for x in interrupted)))
    assert not meta and len(result)==15
    save_csv('results',result)
    totals.update(dict(initial=meter['initial'],balance=meter['latest'],batch_known=meter['cost'],
                 unknown_http=meter['unknown'],account_decrease=meter['initial']-meter['latest'],
                 known_outside_final_traces=meter['cost']-totals['actual_known'],
                 discarded_attempts=meter['attempts']-totals['requests']-totals['retries']))
    data.save(REPORT/'reconciliation.json',dict(totals=dict(totals),resumed_by_cause=reasons,
             restarted_without_prefix=interrupted,seed=42,limit_usd=13.20,floor_usd=.16))
    data.save(REPORT/'hashes.json',{p.name:data.digest(p.read_bytes()) for p in REPORT.iterdir()
              if p.suffix in ('.json','.csv') and p.name!='hashes.json'})
    print(dict(totals),dict(reasons))

if __name__=='__main__':
    main()
