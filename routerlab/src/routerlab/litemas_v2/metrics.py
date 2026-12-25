"""Request-level ledger. Monetary inputs are USD per million tokens."""
from collections import defaultdict
from dataclasses import dataclass,field
from statistics import mean
from math import isfinite
import time

EXTERNAL={'simulator','user','evaluator','handbook','pilot','simulation_tool'}


def prices():
    import json
    from . import ROOT
    rates=json.loads((ROOT/'configs/litemas/v2.prices.json').read_bytes())['rates']
    return {(model,provider,tier):dict(input=i,output=o,cache=c)
            for date,model,provider,tier,i,o,c in rates}


def useful(start,end,excluded,productive=()):
    if excluded is None or start is None or end is None:
        return None
    if end<start:
        raise ValueError('Negative duration')
    sweep=defaultdict(lambda:[0,0])
    for i,intervals in enumerate((excluded,productive)):
        for left,right in intervals:
            if left is None or right is None:
                return None
            if left>right:
                raise ValueError('Invalid interval')
            left,right=max(left,start),min(right,end)
            if right>left:
                sweep[left][i]+=1
                sweep[right][i]-=1
    blocked=active=0
    last=start
    seconds=0.
    for t,(x,y) in sorted(sweep.items()):
        if blocked and not active:
            seconds+=t-last
        blocked+=x
        active+=y
        last=t
    return min(end-start,max(0.,end-start-seconds))


def tokens(usage):
    i=usage.get('prompt_tokens',usage.get('input_tokens'))
    o=usage.get('completion_tokens',usage.get('output_tokens'))
    if any(type(x) is not int or x<0 for x in (i,o)):
        return None,None
    return i,o


def charge(row,prices):
    u=row.get('usage') or {}
    i,o=tokens(u)
    if i is None:
        return None,None
    count=i+o
    model=(row.get('actual') or '').removesuffix(':free')
    key=(model,row.get('provider'),row.get('tier'))
    rates=prices.get(key)
    if not rates or not all(key):
        return count,None
    details=u.get('prompt_tokens_details') or u.get('input_tokens_details') or {}
    cached=details.get('cached_tokens',u.get('cached_tokens'))
    if rates.get('cache',rates['input'])==rates['input']:
        cached=0
    if type(cached) is not int or not 0<=cached<=i:
        return count,None
    cost=((i-cached)*rates['input']+cached*rates.get('cache',rates['input'])+o*rates['output'])/1e6
    if cost<0 or not isfinite(cost):
        raise ValueError('Invalid tariff')
    return count,cost


def total(values):
    return None if any(v is None for v in values) else sum(values)


@dataclass
class Ledger:
    context: dict
    start: float=field(default_factory=time.monotonic)
    end: float|None=None
    attempts: list=field(default_factory=list)
    waits: list=field(default_factory=list)
    productive: list=field(default_factory=list)
    tools: list=field(default_factory=list)
    simulation_events: list=field(default_factory=list)
    failed: bool=False
    source: str='historical-reference-v2-rc1'

    def finish(self):
        if self.end is None:
            self.end=time.monotonic()

    def metrics(self,prices):
        if self.end is None or self.failed:
            raise ValueError('Incomplete episode')
        excluded=list(self.waits)
        productive=list(self.productive)
        unique={}
        unidentified=False
        logical=set()
        for a in self.attempts:
            if not a['used']:
                excluded.append((a['start'],a['end']))
                continue
            productive.append((a['start'],a['end']))
            if a['role'] in EXTERNAL or self.context.get('phase') in ('pilot','handbook'):
                continue
            rid=a.get('request_id')
            if not rid:
                unidentified=True
                continue
            if rid in unique:
                if a!=unique[rid]:
                    raise ValueError('Conflicting request id')
                continue
            if a['logical'] in logical:
                raise ValueError('Two valid attempts for one logical call')
            logical.add(a['logical'])
            unique[rid]=a
        pairs=[charge(a,prices) for a in unique.values()]
        if unidentified:
            pairs.append((None,None))
        return dict(seconds=useful(self.start,self.end,excluded,productive),
                    tokens=total([x for x,_ in pairs]),usd=total([v for _,v in pairs]+self.tools))


def final_attempt(ledgers,prices):
    if not ledgers or any(not x.failed for x in ledgers[:-1]):
        raise ValueError('Do not replay valid tasks')
    if len({x.context['task'] for x in ledgers})!=1:
        raise ValueError('Mixed tasks')
    result=ledgers[-1].metrics(prices)
    seen={}
    for led in ledgers:
        for a in led.attempts:
            key=a.get('request_id') or (id(led),a['logical'],a['attempt'])
            if key in seen and a!=seen[key]:
                raise ValueError('Conflicting billing record')
            seen[key]=a
    result['paid_usd']=total([a.get('billed') for a in seen.values()])
    return result


def aggregate(rows):
    """Complete cases per metric. Partial data never become a full-cohort mean."""
    grouped=defaultdict(dict)
    for row in rows:
        key=row['task']
        if row['seed'] in grouped[key]:
            raise ValueError('Duplicate task seed')
        grouped[key][row['seed']]=row
    result={'n':len(grouped)}
    for name in ('quality','similarity','usd','seconds','tokens'):
        data=[]
        for items in grouped.values():
            values=[r.get(name) for r in items.values()]
            if None not in values:
                data.append(mean(values))
        result[name+'_n']=len(data)
        full=data and len(data)==len(grouped)
        result['sum_'+name]=sum(data) if full else None
        result[name]=mean(data) if full else None
    return result
