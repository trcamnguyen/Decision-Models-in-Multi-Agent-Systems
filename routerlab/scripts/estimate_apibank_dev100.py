"""Offline paired cost projection, conditioned on historical per-level call patterns."""
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import json
from pathlib import Path
import re

import numpy as np

import apibank_dev100 as dev
from routerlab.apibank import progress, etp30

BASE = Path(__file__).resolve().parents[1]
OUT = BASE/'reports/apibank/train100_cost.json'
ROOT = BASE/'runs/apibank'
DECISIONS = ('screen','next_action')


def size(obj):
    # Character count and punctuation/word density fit separately by request kind.
    text=json.dumps(obj,ensure_ascii=False)
    return np.array([len(text),len(re.findall(r"[a-zA-Z]+|[0-9]+|[^\w\s]|_",text))],dtype=float)


def validation_views():
    tasks,banks,fixtures=dev.load()
    views=defaultdict(list)
    for uid,task in tasks.items():
        level=task['level']
        f=fixtures[uid]
        env=dev.Replay(task,banks.get(str(level),{}),f)
        samples=[size(env.view())]
        for i,c in enumerate(f['calls']):
            if level>1:
                event=env.act(dev.call_text('ToolSearcher',dict(keywords=f['search'][i])))
                assert c['name'] in event['output']
                samples.append(size(env.view()))
            assert env.act(dev.call_text(c['name'],c['arguments']))['output']==c['output']
            samples.append(size(env.view()))
        views[level].append(samples)
    return views


def events():
    with (BASE/'reports/apibank/episodes.csv').open(encoding='utf8') as f:
        rows=[r for r in csv.DictReader(f) if r['mode']=='jev']
    assert len(rows)==len(set(r['episode'] for r in rows))==242
    for row in rows:
        uid=row['episode']
        folder='etp_s42_b30_jev114'+('' if row['origin']=='original' else '_restored')
        raw=(ROOT/folder/'jev'/(uid+'.json')).read_bytes()
        assert sha256(raw).hexdigest()==row['trace_sha256']
        t=json.loads(raw)
        left,reviews=etp30.MULTI_LIMIT,0
        for i,s in enumerate(t['steps']):
            for e in t['events'][slice(*s['event_range'])]:
                kind,state=e['kind'],e['state']
                group=kind if kind in DECISIONS or kind=='review' else 'expert'
                extra=np.zeros(2)
                if kind in DECISIONS:
                    aug=progress.features(state,left,reviews)
                    extra=size(dict(progress=aug))-size({})
                else:
                    left-=1
                    reviews+=int(kind=='review')
                yield (int(uid[1]),group,i,len(t['steps']),size(state['task']),size(state),
                       extra,e['input'],e['output'],e['usd'])


def estimate():
    data=validation_views()
    grouped=defaultdict(list)
    for level,group,*record in events():
        grouped[group].append((level,*record))
    prior=Counter(int(ep[1]) for ep in json.loads((BASE/'manifests/apibank_etp_s42_242.json').read_bytes()))
    assert prior=={1:161,2:41,3:40} and {lv:len(v) for lv,v in data.items()}=={1:66,2:17,3:17}
    summary={}
    for group,items in grouped.items():
        x=np.array([[1,*r[4]] for r in items])
        usage=np.array([r[-3:] for r in items])
        beta=np.linalg.lstsq(x,usage[:,0],rcond=None)[0]
        # Infer blended marginal input cost from historical usage and recorded USD.
        if group in DECISIONS:
            rate=usage[:,2].sum()/usage[:,0].sum()
        else:
            rate=np.linalg.lstsq(usage[:,:2],usage[:,2],rcond=None)[0][0]
        assert rate>0
        totals=Counter()
        mapping={}
        for level,i,n,old,_,extra,tokens,output,usd in items:
            # Interpolate each old step's relative position across validation trajectories.
            key=level,i,n
            if key not in mapping:
                pos=i/max(n-1,1)
                mapping[key]=np.mean([v[round(pos*(len(v)-1))] for v in data[level]],axis=0)
            multiplier=len(data[level])/prior[level]
            delta=(mapping[key]-old)@beta[1:]
            delta=max(1-tokens,delta)
            totals['calls']+=multiplier
            totals['input_tokens']+=multiplier*(tokens+delta)
            totals['extra_progress_tokens']+=multiplier*max(0,extra@beta[1:])
            totals['base_usd']+=multiplier*max(0,usd+rate*delta)
        totals['progress_usd']=totals['base_usd']+rate*totals['extra_progress_tokens']
        totals['historical_usd']=usage[:,2].sum()
        totals['historical_calls']=len(items)
        totals['input_rate_per_million']=float(rate*1e6)
        totals['historical_input_fit_mae']=float(np.mean(abs(x@beta-usage[:,0])))
        summary[group]={k:round(float(v),8) for k,v in totals.items()}
    costs={m:round(sum(r['base_usd' if m=='jev' else 'progress_usd'] for r in summary.values()),6)
           for m in progress.METHODS}
    total=round(sum(costs.values()),6)
    return dict(historical_tasks=sum(prior.values()),validation_tasks=sum(map(len,data.values())),
                by_request=summary,usd=costs,total_usd=total,buffer25_usd=round(total*1.25,6),
                scenario_mask_20pct_fewer_calls_usd=round(total-.2*costs['jev_progress_mask'],6),
                assumptions=['Historical rates, output tokens and call counts by level.',
                             'Replace public task view sizes with validation replay sizes.',
                             'Only router inputs receive progress. No assumed masking savings.',
                             'Buffer is a planning scenario, not an upper bound.'])


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    result=estimate()
    OUT.parent.mkdir(parents=True,exist_ok=True)
    OUT.write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
    print(OUT.read_text(encoding='utf8'))
