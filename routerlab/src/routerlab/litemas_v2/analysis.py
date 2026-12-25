"""Post-lock analysis. Neither labels nor strata are imported by the controller."""
from collections import Counter,defaultdict
from itertools import combinations
from math import comb
import json
import random
import statistics

from . import cells


def contrasts(protocol):
    rows=[(m,r) for p,m,r,n in cells() if p==protocol]
    for a,b in combinations(rows,2):
        if a[0]==b[0] and a[1]!=b[1]:
            yield 'RQ2',a,b
        if a[1]==b[1] and (a[0],b[0]) in (('M2','M3'),('M3','M4'),('M2','M4')):
            yield 'RQ3',a,b
        if not a[1] and b[1]=='jev':
            yield 'RQ1',a,b


def holm(ps):
    order=sorted(range(len(ps)),key=ps.__getitem__)
    adjusted=[None]*len(ps)
    last=0
    for rank,i in enumerate(order):
        if not 0<=ps[i]<=1:
            raise ValueError('Invalid p')
        last=max(last,min(1,(len(ps)-rank)*ps[i]))
        adjusted[i]=last
    return adjusted


def paired(left,right,metric,*,strict=False,draws=10000,seed=42):
    """One value per matched unit after averaging seeds. Strict groups by conversation."""
    import numpy as np
    def keyed(rows):
        values=defaultdict(dict)
        for x in rows:
            key=x['uid'],x['source_id']
            s=x.get('seed',42)
            if s in values[key] or x.get(metric) is None:
                raise ValueError('Duplicate or missing')
            values[key][s]=x[metric]
        return {k:statistics.mean(v.values()) for k,v in values.items()}
    a,b=keyed(left),keyed(right)
    if not a or a.keys()!=b.keys():
        raise ValueError('Unequal IDs or sources')
    clusters=defaultdict(list)
    delta=[]
    for key in sorted(a):
        d=b[key]-a[key]
        delta.append(d)
        clusters[key[1] if strict else key].append(d)
    diffs=np.array([sum(z) for z in clusters.values()],float)
    sizes=np.array([len(z) for z in clusters.values()])
    rng=np.random.default_rng(seed)
    wins=sum(d>0 for d in delta)
    losses=sum(d<0 for d in delta)
    n=wins+losses
    binary=not strict and metric=='quality' and set(a.values()).union(b.values())<={0,1}
    sims=[]
    extreme=0
    for start in range(0,draws,500):
        shape=(min(draws-start,500),len(sizes))
        idx=rng.integers(0,len(sizes),size=shape)
        sims.extend(diffs[idx].sum(1)/sizes[idx].sum(1))
        if not binary:
            permutations=(rng.choice([-1,1],size=shape)*diffs).sum(1)
            extreme+=int((abs(permutations)>=abs(diffs.sum())-1e-12).sum())
    p=min(1,2*sum(comb(n,i) for i in range(min(wins,losses)+1))/2**n) if binary else (extreme+1)/(draws+1)
    return dict(n=len(a),clusters=len(sizes),delta=statistics.mean(delta),wins=wins,losses=losses,
                ties=len(a)-n,ci95=np.percentile(sims,[2.5,97.5]).tolist(),p=p)


def blind(rows,seed=42,n=3):
    """Rows carry sanitized task evidence only. Never export the private mapping to raters."""
    rng=random.Random(seed)
    strata=defaultdict(list)
    pairs=defaultdict(dict)
    for x in rows:
        strata[(x['protocol'],x['group'])].append(x)
        pairs[x['protocol'],x['uid'],x['router']][x['method']]=x
    picked={}
    for k in sorted(strata):
        choices=sorted(strata[k],key=lambda x:x['sha'])
        for row in rng.sample(choices,min(len(choices),n)):
            picked[row['sha']]=[row,'random']
    for (protocol,uid,r),pair in pairs.items():
        if r in ('jev','nemotron') and {'M2','M4'}<=pair.keys() and pair['M2']['quality']!=pair['M4']['quality']:
            for m in ('M2','M4'):
                x=pair[m]
                if x['sha'] in picked:
                    picked[x['sha']][1]='both'
                else:
                    picked[x['sha']]=[x,'targeted']
    batch=list(picked.values())
    rng.shuffle(batch)
    return {f'case-{i:04d}':dict(sha=x['sha'],selection=reason) for i,(x,reason) in enumerate(batch)}


def packets(mapping,evidence):
    allowed={'user','tools','executed','answer','effects','criteria'}
    def clean(obj):
        if isinstance(obj,list):
            return [clean(v) for v in obj]
        if isinstance(obj,dict):
            return {k:clean(v) for k,v in obj.items() if k not in {
                'method','router','model','task_id','episode','score','etp','provider','seed',
                'request_id','decision','author','framework','similarity','quality','sha','mode'}}
        return obj
    return {k:clean({f:v for f,v in evidence[x['sha']].items() if f in allowed})
            for k,x in mapping.items()}


def agreement(x,y):
    if not x or x.keys()!=y.keys() or not set(x.values()).union(y.values())<={0,1}:
        raise ValueError('Incomplete ratings')
    observed=statistics.mean(x[k]==y[k] for k in x)
    a,b=statistics.mean(x.values()),statistics.mean(y.values())
    expected=a*b+(1-a)*(1-b)
    return dict(n=len(x),agreement=observed,kappa=None if expected==1 else (observed-expected)/(1-expected))


def behavior(experts,screens,verdicts,actions,passed):
    # Only executed business actions, not proposal drafts. Retain invalid attempts.
    keys=[json.dumps([a.get('name',a.get('tool')),a.get('arguments')],sort_keys=True) for a in actions]
    failed=any(a.get('error') or a.get('exception') for a in actions)
    return dict(switch=(sum(a!=b for a,b in zip(experts,experts[1:])),max(0,len(experts)-1)),
                escalate=(screens.count('ESCALATE'),len(screens)),revise=(verdicts.count('REVISE'),len(verdicts)),
                recovery=(int(failed and passed),int(failed)),
                repeat=(sum(a==b for a,b in zip(keys,keys[1:])),max(0,len(keys)-1)))
