"""Separate quality reuse and full measurement costs. Never backfill prices with invoices."""
import csv
import json
from statistics import mean
from collections import defaultdict
from audit_litemas_v2 import ROOT, OUT, read, rows, data
from routerlab.litemas_v2 import cells,SPEC
from routerlab.litemas_v2.analysis import contrasts,blind

NAMES={'M1':'routing_only','M2':'litemas','M3':'litemas_progress','M4':'litemas_progress'}
LABEL={'jev':'Jev 1.14','nemotron':'Nemotron','deepseek':'DeepSeek','gemini':'Gemini Decisions','':''}


def write(name,items):
    with (OUT/name).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(items[0]))
        w.writeheader()
        w.writerows(items)


def estimate(p,m,r,n,prior,obs):
    if obs:
        return sum(x['raw_usd'] for x in obs),'same historical cell'
    if p=='strict':
        # Strict only, using the observed Strict cells and router-specific scaling.
        return {'jev':.169,'nemotron':.145,'deepseek':.28,'gemini':.25}[r],'Strict-only proxy'
    if p=='etp' and m=='Single':
        return .03177165596*n/100,'matched Train-100'
    base=prior['apibank' if p=='etp' else p,NAMES.get(m,m),LABEL[r]]
    return float(base['full_api_usd'])*n/int(base['n']),'v1 proxy scaled by N, Progress for M4'


def main():
    prior={(r['benchmark'],r['method'],r['router']):r for r in rows(ROOT/'reports/litemas_v1/matrix.csv')}
    evidence=read(OUT/'api_evidence.json')+read(OUT/'sandbox_evidence.json')
    reprice=read(OUT/'reprice.json')
    index=defaultdict(list)
    for x in evidence:
        index[x['protocol'],x['method'],x['router']].append(x)
    matrix=[]
    selected=[]
    for p,m,r,n in cells():
        obs=index[p,m,r]
        assert not obs or len(obs)==len({x['uid'] for x in obs})==n
        reason='no matched run'
        if p=='etp' and m=='Single':
            reason='old Single 30 differs from matched v1'
        if p=='toolsandbox' and m=='M1' and r=='deepseek':
            reason='old router 1017, not 1214'
        if obs:
            reason='eligible'
            if any(x.get('replay_error') for x in obs):
                reason='replay drift'
            if p=='etp' and any(x['providers']!=['PrimeIntellect'] for x in obs):
                reason='mixed Qwen providers, not the Flex policy'
            over=sum(x.get('oversize',False) for x in obs)
            if over:
                reason=f'{over} scenarios over cap 7, rerun full configuration'
        keep=reason=='eligible'
        if keep:
            selected.extend(obs)
        usd,basis=estimate(p,m,r,n,prior,obs)
        pilot=0 if p=='strict' else 13 if p=='toolsandbox' else 20 if m=='SkillOrchestra' else 100
        tokens_ok=keep and all(x['tokens'] is not None for x in obs) and p!='toolsandbox'
        normalized=[reprice.get(x['sha'],{}).get('usd') for x in obs] if keep else []
        costs=[x for x in normalized if x is not None]
        record=dict(protocol=p,method=m,router=r,n=n,checkpoint=SPEC['routers'][r][0] if r else '',
                    status='quality_reuse' if keep else 'run',reason=reason,
                    historical_pass=sum(x['quality'] for x in obs) if obs else None,
                    passed=sum(x['quality'] for x in obs) if keep else None,
                    quality=round(mean(x['quality'] for x in obs),7) if keep else None,
                    similarity=round(mean(x['similarity'] for x in obs),7) if keep and p=='toolsandbox' else None,
                    quality_missing=0 if keep else n,usd=mean(costs) if len(costs)==n else None,
                    usd_missing=n-len(costs),seconds=None,seconds_missing=n,
                    tokens=round(mean(x['tokens'] for x in obs),3) if tokens_ok else None,
                    tokens_missing=0 if tokens_ok else n,
                    sum_tokens=sum(x['tokens'] for x in obs) if tokens_ok else None,
                    sum_usd=sum(costs) if len(costs)==n else None,sum_seconds=None,
                    resource_note='historical tariff only where fully joined, no retry timestamps'+
                    ('; no worker request IDs' if p=='toolsandbox' else ''),
                    pilot_n=pilot,pilot_proxy_usd=round(usd*pilot/n,6),
                    quality_proxy_usd=0 if keep else round(usd,6),full_proxy_usd=round(usd,6),basis=basis)
        matrix.append(record)
    assert len(matrix)==46 and len(selected)==sum(x['n']-x['quality_missing'] for x in matrix)
    write('matrix.csv',matrix)
    pairs=[]
    for x in selected:
        key=x['uid'] if x['protocol']=='toolsandbox' else x['source']
        pairs.append(dict(protocol=x['protocol'],method=x['method'],router=x['router'],uid=x['uid'],
                    source_id=key,seed=42,group=x['group'],sha=x['sha'],quality=x['quality'],
                    similarity=x.get('similarity'),usd=reprice.get(x['sha'],{}).get('usd'),seconds=None,
                    tokens=x['tokens'] if x['protocol']!='toolsandbox' else None))
    write('paired_inputs.csv',pairs)
    write('results.csv',[{k:x[k] for k in ('protocol','method','router','n','passed','quality','similarity',
                                         'usd','seconds','tokens')} for x in matrix])
    write('contrasts.csv',[dict(protocol=p,family=q,left='/'.join(a),right='/'.join(b))
        for p in SPEC['units'] for q,a,b in contrasts(p)])
    data.save(OUT/'blind_plan_private.json',blind([x for x in selected if x['protocol']!='strict']))
    budget=[]
    for p in SPEC['units']:
        block=[x for x in matrix if x['protocol']==p]
        item=dict(protocol=p,cells=len(block),reused=sum(x['status']=='quality_reuse' for x in block),
                  missing=sum(x['quality_missing'] for x in block),pilot_n=sum(x['pilot_n'] for x in block))
        for scope in ('pilot','quality','full'):
            cost=sum(x[scope+'_proxy_usd'] for x in block)
            item[scope]=round(cost,5)
            item[scope+'_with_30pct']=round(cost*1.3,5)
        budget.append(item)
        print(item)
    write('budget.csv',budget)


if __name__=='__main__':
    main()
