"""Offline trace lock, replay and paired ETP adjudication for the LLM arm."""
from collections import Counter, deque, defaultdict
from types import SimpleNamespace
from unittest.mock import Mock, patch
import argparse
import math
import statistics

import audit_apibank_b30 as audit
from audit_apibank_restored import JsonReplay, ONLINE
from run_apibank_core_deepseek import (OUT, ROOT, EXPERT, ROUTER, base, cohort, csv, digest,
                                       episode, frozen, json, read, save)

REPORT = ROOT/'reports/apibank/core_deepseek242'
AUD = OUT/'audit'


def actions(t):
    return [s['action'] for s in t['steps']]


def writes(t):
    return [a for a in audit.writes(actions(t)) if a['name'] not in ('Translate','Dictionary','GetToday')]


def evidence(t):
    return [a for a in audit.successful(actions(t)) if a['name'] not in ('ToolSearcher','CheckToken','GetUserToken')]


def reference(r):
    mode = 'single' if r['mode'].startswith('single') else r['mode']
    for sub in ['etp_s42_b30_jev114','etp_s42_b30_jev114_restored','etp_s42_v1','etp_s42_single30_242']:
        path = base.ROOT/sub/mode/(r['episode']+'.json')
        if path.exists() and digest(path.read_bytes())==r['trace_sha256']:
            return read(path)
    raise ValueError(r['episode'])


def grade(t, group, prior):
    effects = writes(t)
    if group!='state' and not t['answer']:
        return 0,'no delivered answer'
    if group!='lookup' and not effects:
        return 0,'no successful write'
    if group=='lookup' and effects:
        return 0,'unexpected write'
    for r in prior:
        if r['etp']!='1':
            continue
        ref = reference(r)
        assert ref['initial']==t['initial']
        if evidence(t)==evidence(ref) and t['answer']==ref['answer']:
            return 1,'same evidence '+r['trace_sha256'][:12]
        if group=='state' and effects==writes(ref) and not any(
                a['name'] in ('EmailReminder','SendEmail') for a in effects):
            return 1,'same verified effects '+r['trace_sha256'][:12]
    return None,'review'


def replay(batch, files):
    pending = deque()
    def recorded(name,args):
        if not pending or (name,args)!=(pending[0]['name'],pending[0]['arguments']):
            raise ValueError('rejected input')
        return pending.popleft()['output']
    run = frozen.prepare('apibank','litemas')
    with cohort.environment(recorded) as catalog, patch.object(audit.pilot,'EXPERT',EXPERT):
        from apis.register_user import RegisterUser
        for uid, ps in batch.items():
            t=read(files[uid])
            assert episode.public(ps,catalog)==t['initial']
            pending.extend(a for a in actions(t) if a['name'] in ONLINE and a.get('output') is not None)
            tokens=[a['output']['token'] for a in actions(t) if a['name']=='RegisterUser' and audit.v1.ok(a)]
            ids=[int(a['output']) for a in actions(t) if a['name']=='AppointmentRegistration' and audit.v1.ok(a)]
            client=JsonReplay(t['events'])
            with patch.object(RegisterUser,'generate_token',side_effect=tokens),patch(
                    'apis.appointment_registration.random',SimpleNamespace(randint=Mock(side_effect=ids))):
                result=run(t['initial'],ps[0].level,client)
            assert not pending and client.events==t['events'] and client.gen<=30,uid
            for k,v in result.items():
                assert episode.fingerprint(v)==episode.fingerprint(t[k]),(uid,k)
    print('Verified native replay',len(batch))


def metrics(t):
    e=t['events']
    counts=Counter(a['kind'] for a in e)
    gen=len(e)-counts['screen']-counts['next_action']
    errors=[a for a in actions(t) if a.get('exception')]
    structural=[a for a in errors if str(a['exception']).startswith(
        ('Tool unavailable.','Invalid arguments for this schema.','Expected one valid bracketed action'))]
    assert gen<=30 and len(t['steps'])<=10
    return dict(stop=t['stop'],actions=len(t['steps']),errors=len(errors),structural=len(structural),
                generations=gen,screen=counts['screen'],route=counts['next_action'],review=counts['review'],
                escalate=sum(a.get('choice')=='ESCALATE' for a in e),
                revise=sum(d.get('verdict')=='REVISE' for s in t['steps'] for d in s['prediction']['drafts']),
                usd=sum(a['usd'] for a in e),seconds=t['seconds'])


def main(args):
    frozen.verify()
    protocol=read(OUT/'protocol.json')
    assert protocol['runner']==digest((ROOT/'scripts/run_apibank_core_deepseek.py').read_bytes())
    assert protocol['lock']==digest((ROOT/frozen.LOCK).read_bytes())
    files={p.stem:p for p in sorted((OUT/'traces').glob('*.json'))}
    assert set(files)==set(protocol['reference']) and len(files)==242
    locked={u:digest(p.read_bytes()) for u,p in files.items()}
    base.freeze(AUD/'locked.json',locked)
    if args.replay:
        replay(cohort.cohort(),files)
        base.freeze(AUD/'replay.json',locked)
    assert read(AUD/'replay.json')==locked
    refs=defaultdict(list)
    with (ROOT/'reports/apibank/episodes.csv').open(encoding='utf-8-sig') as f:
        for r in csv.DictReader(f):
            refs[r['episode']].append(r)
    notes=read(REPORT/'review.json') if (REPORT/'review.json').exists() else {}
    models=Counter()
    requests=set()
    results=[]
    pending={}
    for u,p in files.items():
        t=read(p)
        qrow=next(r for r in refs[u] if r['mode']=='jev')
        q=reference(qrow)
        assert t['initial']==q['initial'] and t['episode']==u and t['mode']=='litemas'
        assert isinstance(t['resumed'],bool)
        assert t['framework']['mode']=='litemas' and all(d['progress'] is None for d in t['framework']['decisions'])
        journal=[json.loads(x)['response'] for x in (OUT/'journals'/(u+'.jsonl')).read_bytes().splitlines()]
        assert len(t['events'])==len(journal)
        for e,j in zip(t['events'],journal):
            m=e['model']
            if e['kind'] in ('next_action','screen'):
                assert m.split('-202')[0]==ROUTER
            else:
                assert m==EXPERT
            assert m==j['model'] and e['request_id']==j['id'] and j['id'] not in requests
            requests.add(j['id'])
            assert math.isclose(e['usd'],j['usage'].get('cost',j['usage'].get('cost_usd')))
            models[m]+=1
        group=qrow['group']
        label,reason=grade(t,group,refs[u])
        if u in notes:
            assert notes[u]['sha']==locked[u]
            label,reason=notes[u]['etp'],notes[u]['reason']
            assert label in (0,1) and reason
        if label is None:
            pending[u]=dict(group=group,user=t['initial']['user'],done=evidence(t),answer=t['answer'])
        row=dict(episode=u,group=group,family=qrow['family'],etp=label,reason=reason,
                 qwen_etp=int(qrow['etp']),sha=locked[u],resumed=t['resumed'],**metrics(t))
        row.update({'qwen_'+k:v for k,v in metrics(q).items()})
        results.append(row)
    save(AUD/'pending.json',pending)
    save(AUD/'inspection.json',results)
    print('Models',models,'pending',len(pending),'ETP',Counter(r['etp'] for r in results))
    if pending:
        return
    REPORT.mkdir(exist_ok=True,parents=True)
    with (REPORT/'paired.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(results[0]))
        w.writeheader()
        w.writerows(results)
    summary=dict(models=models,unique_requests=len(requests))
    for prefix in ['','qwen_']:
        lat=[r[prefix+'seconds'] for r in results if prefix or not r['resumed']]
        summary['qwen' if prefix else 'deepseek']={**{k:sum(r[prefix+k] for r in results) for k in
            ('etp','actions','errors','structural','generations','screen','route','review','escalate','revise','usd')},
            'structural_tasks':sum(r[prefix+'structural']>0 for r in results),
            'latency_n':len(lat),'median_s':statistics.median(lat),
            'p95_s':statistics.quantiles(lat,n=100,method='inclusive')[94]}
    wins=sum(r['etp']>r['qwen_etp'] for r in results)
    losses=sum(r['etp']<r['qwen_etp'] for r in results)
    n=wins+losses
    summary.update(wins=wins,losses=losses,p=min(1.,2*sum(math.comb(n,i) for i in range(min(wins,losses)+1))/2**n))
    import numpy as np
    families=defaultdict(list)
    for r in results:
        families[r['family']].append(r['etp']-r['qwen_etp'])
    groups=[families[k] for k in sorted(families)]
    diff=np.array([sum(g) for g in groups])
    sizes=np.array([len(g) for g in groups])
    rng=np.random.default_rng(42)
    draws=rng.integers(len(groups),size=(100000,len(groups)))
    summary['family_ci_pp']=np.percentile(100*diff[draws].sum(axis=1)/sizes[draws].sum(axis=1),[2.5,97.5]).tolist()
    summary['families']=len(groups)
    summary['groups']={}
    for key in ['lookup','state','mixed','L1','L2','L3']:
        sub=[r for r in results if r['episode'].startswith(key) or r['group']==key]
        summary['groups'][key]=dict(n=len(sub),deepseek=sum(r['etp'] for r in sub),qwen=sum(r['qwen_etp'] for r in sub))
    meter=read(OUT/'meter.json')
    assert math.isclose(meter['cost'],summary['deepseek']['usd']) and not meter['pending']
    summary.update(attempts=meter['attempts'],unconfirmed_cost_attempts=meter['unknown'])
    save(REPORT/'summary.json',summary)
    print(summary)


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    parser=argparse.ArgumentParser()
    parser.add_argument('--replay',action='store_true')
    main(parser.parse_args())
