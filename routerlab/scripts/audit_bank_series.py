"""Read locked predictions only. Never invokes inference or online tools."""
import csv, json, argparse, math
from collections import Counter, defaultdict
from contextlib import redirect_stdout
from io import StringIO
from statistics import mean
from collect_bank_series import ROOT,OUT,BASE,ARMS,queue,folder,data,sr,cohort,episode
from routerlab.apibank.native import native
from routerlab.litemas_v2.metrics import Ledger,prices,final_attempt,aggregate
from score_litemas_v2 import locked
import audit_apibank_core_deepseek as ref

REPORT=ROOT/'reports/apibank/v2_remaining'
PAPER=ROOT.parents[1]/'paper-apibank/routerlab'

def rows(p):
    with p.open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))

def save_csv(name,records):
    if not records: return
    REPORT.mkdir(exist_ok=True,parents=True)
    path=REPORT/(name+'.csv')
    with path.with_suffix('.tmp').open('w',encoding='utf8',newline='') as f:
        w=csv.DictWriter(f,list(records[0]))
        w.writeheader()
        w.writerows(records)
    path.with_suffix('.tmp').replace(path)

def priors():
    candidates=defaultdict(list)
    groups={}
    for r in rows(ref.REPORT/'paired.csv'):
        u=r['episode']
        groups[u]=r['group']
        candidates[u].append((ref.OUT/'traces'/(u+'.json'),r['sha'],int(r['etp'])))
    for r in rows(ROOT/'reports/apibank/jev_sr242/paired.csv'):
        u=r['episode']
        candidates[u].append((BASE/'etp242_jev114_qwen_sr/traces'/r['arm']/(u+'.json'),r['sha'],int(r['etp'])))
    if (PAPER/'reports/apibank/independent242/episodes.csv').exists():
        for r in rows(PAPER/'reports/apibank/independent242/episodes.csv'):
            if r['row'].startswith('qwen_'):
                u=r['episode']
                candidates[u].append((PAPER/'runs/apibank/independent242_v1/episodes'/r['row']/(u+'.json'),r['sha'],int(r['etp'])))
    old=defaultdict(list)
    for r in rows(ROOT/'reports/apibank/episodes.csv'):
        old[r['episode']].append(r)
    assert len(groups)==242
    return groups,candidates,old

def compare(t,group,prior,old):
    effects=ref.writes(t)
    if group!='state' and not t['answer']:
        return 0,'no delivered answer'
    if group!='lookup' and not effects:
        return 0,'no successful write'
    if group=='lookup' and effects:
        return 0,'unexpected write'
    for path,sha,label in prior:
        assert data.digest(path.read_bytes())==sha
        prev=data.read(path)
        assert prev['initial']==t['initial']
        if ref.evidence(t)==ref.evidence(prev) and t['answer']==prev['answer']:
            return label,'same evidence and answer '+sha[:12]
        if label and group=='state' and effects==ref.writes(prev) and not any(
                a['name'] in ('EmailReminder','SendEmail') for a in effects):
            return 1,'same verified effects '+sha[:12]
    return ref.grade(t,group,old)

def main(p):
    items=queue()
    assert items==data.read(OUT/'protocol.json')['cells']
    items=[x for x in items if x['benchmark']==p]
    manifest,points=data.build(BASE)
    assert manifest==data.read(ROOT/'manifests/apibank_jev_s42.json')
    index={pt.key:pt for pt in points}
    strict=p=='strict'
    if not strict:
        groups,candidates,old=priors()
        batch=cohort.cohort()
    labels=REPORT/'review.json'
    labels=data.read(labels) if labels.exists() else {}
    rates=prices()
    seen=set()
    pending={}
    allrows=[]
    missing=[]
    with native(BASE) as (catalog,judge):
        for ctx in items:
            d=folder(ctx)
            u=ctx['task']
            recovered=(d/'recovered/locked.json').exists()
            if recovered:
                assert not (d/'locked.json').exists()
                d=d/'recovered'
            if not (d/'locked.json').exists():
                missing.append(dict(**ctx,status='unresolved' if (d/'attempt.json').exists() else 'open'))
                continue
            actual,t,hashes=locked(d)
            assert actual==ctx
            sha=hashes['trace.json']
            audit=data.read(d/'attempt.json')
            if recovered:
                resume=audit['continuation']
                prior=d.parent/resume['previous']
                assert data.digest(prior.read_bytes())==resume['previous_sha']
                assert audit['responses'][:resume['retained']]==data.read(prior)['responses']
            ledger=Ledger(**audit['ledger'])
            calls=[a for a in ledger.attempts if a['used']]
            assert len(calls)==len(t['events'])==len(audit['responses'])
            for a,e,raw in zip(calls,t['events'],audit['responses']):
                rid=a['request_id']
                assert rid==e['request_id']==raw.get('id') and a['actual']==e['model']==raw['model']
                if rid:
                    assert rid not in seen,rid
                    seen.add(rid)
                assert math.isclose(a['billed'],e['usd'])
            metrics=final_attempt([ledger],rates)
            if recovered:
                metrics['seconds']=None
            generations=sum(a['role'] in ('expert','review') for a in calls)
            if strict:
                pt=index[u]
                assert t['events'][0]['state']['task']==sr.visible(pt,catalog) and generations<=6
                with redirect_stdout(StringIO()):
                    r=judge(pt,t['prediction']['call'])
                quality,reason=int(r['correct']),r['reason']
                source=pt.episode
            else:
                assert t['initial']==episode.public(batch[u],catalog)
                assert len(t['steps'])<=10 and generations<=30
                source=u
                group=groups[u]
                quality,reason=compare(t,group,candidates[u],old[u])
                if quality is None:
                    evidence=dict(task=u,group=group,user=t['initial']['user'],done=ref.evidence(t),answer=t['answer'])
                    key=data.digest(json.dumps(evidence,ensure_ascii=False,sort_keys=True).encode())
                    if key in labels:
                        quality,reason=labels[key]
                        assert quality in (0,1) and reason
                    else:
                        pending.setdefault(key,dict(evidence=evidence,traces=[]))['traces'].append(sha)
            allrows.append(dict(**ctx,source=source,quality=quality,reason=reason,sha=sha,**metrics,
                       recovered=int(recovered),generations=generations,requests=len(calls),retries=len(ledger.attempts)-len(calls),
                       actual_known=sum(a.get('billed') or 0 for a in ledger.attempts),
                       unknown=sum(a.get('billed') is None for a in ledger.attempts)))
    if not strict:
        data.save(OUT/'pending.json',pending)
    save_csv(p+'_units',allrows)
    data.save(OUT/(p+'_missing.json'),missing)
    summary=[]
    for m,r in sorted(ARMS[p]):
        matches=[x for x in allrows if x['method']==m and x['router']==r]
        n=447 if strict else 242
        known=[x['quality'] for x in matches if x['quality'] is not None]
        agg=aggregate(matches)
        complete=len(matches)==n
        entry=dict(benchmark=p,method=m,router=r,expected=n,locked=len(matches),
                   scored=len(known),passed=sum(known) if len(known)==n else None,
                   accuracy=mean(known) if len(known)==n else None,
                   mean_seconds=agg.get('seconds') if complete else None,mean_tokens=agg.get('tokens') if complete else None,
                   mean_usd=agg.get('usd') if complete else None,actual_known=sum(x['actual_known'] for x in matches),
                   recovered=sum(x['recovered'] for x in matches),
                   unknown_bills=sum(x['unknown'] for x in matches),retries=sum(x['retries'] for x in matches))
        summary.append(entry)
        print(m,r,len(matches),len(known),entry['passed'],round(entry['actual_known'],6),entry['retries'])
    save_csv(p+'_summary',summary)
    print('missing',len(missing),'distinct pending',len(pending))

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('protocol',choices=['strict','etp'])
    main(parser.parse_args().protocol)
