"""Reconcile offline review decisions by immutable trajectory IDs. No network calls."""
from collections import Counter
from itertools import combinations
from audit_apibank_etp import OUT, AUD, MODES, read, save, finalize, table


def reconcile(rows):
    judgments={}
    for path in sorted(AUD.glob('review_*.txt')):
        for line in path.read_text(encoding='utf8').splitlines():
            if not line.strip():continue
            who,reason=line.split('|',1)
            sign,*ids=who.split()
            assert sign in ('+','-') and ids and reason.strip()
            for prefix in ids:
                matches=[r for r in rows if r['id'].startswith(prefix)]
                assert len(matches)==1,prefix
                key=matches[0]['id']
                assert key not in judgments
                judgments[key]=(sign=='+',reason.strip())
    pending=[r['id'] for r in rows if r['evidence'].startswith('review') and r['id'] not in judgments]
    assert not pending,pending
    save(AUD/'decisions.json',judgments)
    print('content and state adjudications',len(judgments))


def detail(rows):
    decisions=read(AUD/'decisions.json')
    summaries={}
    pairs=[]
    costs=0
    for mode in MODES:
        part=[r for r in rows if r['mode']==mode]
        wins=set()
        failures=Counter()
        events=Counter()
        stop=Counter()
        mismatches=Counter()
        for r in part:
            flag=decisions[r['id']][0] if r['id'] in decisions else r['evidence']=='verified_effect'
            trace=read(OUT/mode/(r['episode']+'.json'))
            for event in trace['events']:
                events[event['kind']]+=1
            costs+=r['usd']
            if flag:wins.add(r['episode'])
            else:
                failures[r['evidence']]+=1
                stop[r['stop']]+=1
            mismatches[str(int(flag))+'_'+str(int(r['matches']==r['points'] and not r['extra']))]+=1
        summaries[mode]=dict(passed=sorted(wins),actions=events,failure_evidence=failures,
                             failed_termination=stop,etp_and_all_positions=mismatches)
    for a,b in combinations(MODES,2):
        s=set(summaries[a]['passed'])
        t=set(summaries[b]['passed'])
        x,y=len(s-t),len(t-s)
        # Matched episode counts are descriptive. Correlated templates limit interpretation.
        pairs.append(dict(left=a,right=b,wins=x,losses=y,both_pass=len(s&t),both_fail=78-len(s|t),
                          diff_pp=round((x-y)*100/78,3),only_left=' '.join(sorted(s-t)),only_right=' '.join(sorted(t-s))))
    table(AUD/'pairs.csv',pairs)
    meter=read(OUT/'meter.json')
    result=dict(modes=summaries,completed_usd=costs,meter_usd=meter['cost'],
                balance_delta=meter['initial']-meter['latest'],
                interrupted_events=sum(len(read(p)['events']) for p in (OUT/'errors').glob('*.json')))
    save(AUD/'analysis.json',result)
    print('USD',result['completed_usd'],result['meter_usd'],result['balance_delta'])


if __name__=='__main__':
    rows=read(AUD/'checked.json')
    reconcile(rows)
    finalize()
    detail(rows)
