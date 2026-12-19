"""Offline analysis of locked task labels. Requires NumPy only."""
from collections import Counter
import csv
import json
import math
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
MODES = ('single10', 'single30', 'fixed', 'route_only', 'jev')
PRIMARY = [('route_only', 'single30'), ('route_only', 'fixed'),
           ('jev', 'single30'), ('jev', 'fixed')]
PAIRS = PRIMARY + [('jev', 'route_only'), ('single30', 'single10')]
COUNTS = ('etp actions errors generations decisions proposer binder verifier review screen '
          'next_action escalate revise accept actions_rewritten_after_feedback first_stop changed_action').split()


def load():
    manifest = json.loads((HERE.parents[1]/'manifests/apibank_etp_s42_242.json').read_bytes())
    data = {ep: {} for ep in sorted(manifest)}
    with (HERE/'episodes.csv').open(encoding='utf-8-sig', newline='') as f:
        for row in csv.DictReader(f):
            ep, mode = row['episode'], row['mode']
            if mode not in MODES or mode in data[ep]:
                raise ValueError((ep, mode))
            for k in COUNTS:
                row[k] = int(row[k])
            row['usd'] = float(row['usd'])
            if (row['etp'] not in (0, 1) or row['origin'] != manifest[ep]['origin']
                    or row['level'] != ep[:2] or len(row['trace_sha256']) != 64
                    or row['actions'] > (30 if mode == 'single30' else 10)
                    or row['generations'] > {'single10':10, 'fixed':20}.get(mode,30)
                    or row['generations'] != sum(row[k] for k in ('proposer','binder','verifier','review'))
                    or row['decisions'] != row['next_action'] + row['screen']):
                raise ValueError((ep, mode))
            data[ep][mode] = row
    if len(data) != 242 or any(set(v) != set(MODES) for v in data.values()):
        raise ValueError('Incomplete matched set')
    for ep, tasks in data.items():
        if len({(r['family'],r['group']) for r in tasks.values()}) != 1:
            raise ValueError(ep)
    return data


def write(name, rows):
    with (HERE/name).open('w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def holm(ps):
    adjusted = [None]*len(ps)
    last = 0.
    for rank, i in enumerate(sorted(range(len(ps)), key=ps.__getitem__)):
        last = max(last, min(1., (len(ps)-rank)*ps[i]))
        adjusted[i] = last
    return adjusted


def sign_flip(values):
    distribution = {0:1}
    for v in map(int,values):
        if v:
            new = Counter()
            for s, count in distribution.items():
                new[s+v] += count
                new[s-v] += count
            distribution = new
    return sum(n for s,n in distribution.items() if abs(s)>=abs(sum(values)))/sum(distribution.values())


def analyze(data):
    tasks = list(data.values())
    diffs = np.array([[t[a]['etp'] - t[b]['etp'] for a,b in PAIRS] for t in tasks])
    families = [t['fixed']['family'] for t in tasks]
    groups = np.array([diffs[np.array(families)==fam].sum(axis=0) for fam in sorted(set(families))])
    rng = np.random.default_rng(42)
    # Resample identical task indices across systems. Keep peak memory bounded.
    boot = np.concatenate([diffs[rng.integers(len(tasks),size=(1000,len(tasks)))].mean(axis=1)
                           for _ in range(100)])
    ci = np.percentile(boot*100,[2.5,97.5],axis=0)
    results = []
    for j,(a,b) in enumerate(PAIRS):
        w, l = int(sum(diffs[:,j]>0)), int(sum(diffs[:,j]<0))
        p = min(1., 2*sum(math.comb(w+l,i) for i in range(min(w,l)+1))/2**(w+l))
        results.append(dict(method=a,baseline=b,primary=j<len(PRIMARY),wins=w,losses=l,
                            ties=len(tasks)-w-l,delta_pp=100*(w-l)/len(tasks),
                            low_pp=ci[0,j],high_pp=ci[1,j],p=p,families=len(groups),
                            family_p=sign_flip(groups[:,j])))
    for col in ['p','family_p']:
        for row,p in zip(results,holm([x[col] for x in results if x['primary']])):
            row['holm_'+col] = p
    return results


def main():
    data = load()
    write('paired.csv',[dict(episode=ep,**{m:t[m]['etp'] for m in MODES}) for ep,t in data.items()])
    write('comparisons.csv',analyze(data))
    summary = []
    strata = [('all','all')] + [(k,v) for k in ('level','group','origin')
                               for v in sorted({t['fixed'][k] for t in data.values()})]
    for k,v in strata:
        for mode in MODES:
            rows = [t[mode] for t in data.values() if k=='all' or t[mode][k]==v]
            totals = {c:sum(r[c] for r in rows) for c in COUNTS}
            stops = Counter(r['stop'] for r in rows)
            summary.append(dict(stratum=k,subset=v,mode=mode,n=len(rows),
                                pct=round(totals['etp']*100/len(rows),4),**totals,
                                usd=round(math.fsum(r['usd'] for r in rows),10),
                                **{s:stops[s] for s in ('repeat','delivered','limit','generation_limit','no_release')}))
    write('summary.csv',summary)
    print('Verified 242 matched tasks across five configurations.')


if __name__ == '__main__':
    main()
