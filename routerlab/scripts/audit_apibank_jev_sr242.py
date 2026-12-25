"""Offline paired evaluation. Match only SHA-verified evidence, lock new reviews by SHA."""
import argparse
import csv
import json
import math
import os
from collections import Counter, defaultdict, deque
from types import SimpleNamespace
from unittest.mock import Mock, patch
import audit_apibank_core_deepseek as ref
import run_apibank_jev_sr242 as run
from run_apibank_jev_sr242 import (ARMS, OUT, ROOT, PAPER, cohort, episode, digest,
                                   backend, base, read, save, paper, TLS)
REPORT=ROOT/'reports/apibank/jev_sr242'
AUD=OUT/'audit'


def csvrows(path):
    with path.open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def records():
    assert read(OUT/'protocol.json')==run.protocol()
    revision=run.Path(paper.factorial.rev.__file__)
    assert digest(revision.read_bytes())==read(paper.OUT/'protocol.json')['hashes'][revision.name]
    ids=read(cohort.MANIFEST)
    files={p.parent.name+'/'+p.stem:p for p in sorted((OUT/'traces').glob('*/*.json'))}
    locked=read(AUD/'locked.json') if (AUD/'locked.json').exists() else {}
    assert locked.keys()<=files.keys()
    for key,p in files.items():
        assert p.stem in ids and p.parent.name in ARMS
        h=digest(p.read_bytes())
        assert locked.setdefault(key,h)==h
    save(AUD/'locked.json',locked)
    return files,locked


def replay(files,locked,follow=False):
    pending=deque()
    def recorded(name,args):
        if not pending or (name,args)!=(pending[0]['name'],pending[0]['arguments']):
            raise ValueError('rejected input')
        return pending.popleft()['output']
    def offline():
        raise AssertionError('Unrecorded request')
    done=read(AUD/'replay.json') if (AUD/'replay.json').exists() else {}
    batch=cohort.cohort()
    with cohort.environment(recorded) as catalog, patch.dict(os.environ,{'OPENROUTER_API_KEY':'offline'}), patch.object(
            backend,'post_json',lambda *a:TLS.client.transport(*a)):
        from apis.register_user import RegisterUser
        while True:
            for key,p in files.items():
                if key in done:
                    assert done[key]==locked[key]
                    continue
                uid=p.stem
                t=read(p)
                assert episode.public(batch[uid],catalog)==t['initial']
                a=ref.actions(t)
                pending.extend(x for x in a if x['name'] in ref.ONLINE and x.get('output') is not None)
                tokens=[x['output']['token'] for x in a if x['name']=='RegisterUser' and ref.audit.v1.ok(x)]
                ids=[int(x['output']) for x in a if x['name']=='AppointmentRegistration' and ref.audit.v1.ok(x)]
                with patch.object(RegisterUser,'generate_token',side_effect=tokens),patch(
                        'apis.appointment_registration.random',SimpleNamespace(randint=Mock(side_effect=ids))):
                    result=run.execute(p.parent.name,uid,SimpleNamespace(reserve=offline),t['initial'])
                assert not pending and len(result['events'])==len(t['events']),key
                for e,j in zip(result['events'],t['events']):
                    e['seconds']=j['seconds']
                for k,v in result.items():
                    if k not in ('seconds','resumed'):
                        assert episode.fingerprint(v)==episode.fingerprint(t[k]),(key,k)
                done[key]=locked[key]
                if len(done)%20==0:
                    save(AUD/'replay.json',done)
                    print('Verified',len(done),flush=True)
            save(AUD/'replay.json',done)
            if not follow or len(done)==484:
                break
            run.time.sleep(15)
            files,locked=records()
    assert done==locked
    print('Replay',len(done),flush=True)


def compare(t,group,priors):
    effects=ref.writes(t)
    if group!='state' and not t['answer']:
        return 0,'no delivered answer'
    if group!='lookup' and not effects:
        return 0,'no successful write'
    if group=='lookup' and effects:
        return 0,'unexpected write'
    for path,sha,etp in priors:
        if path is None:
            continue
        assert digest(path.read_bytes())==sha
        prev=read(path)
        assert prev['initial']==t['initial']
        if ref.evidence(t)==ref.evidence(prev) and t['answer']==prev['answer']:
            return etp,'same evidence and answer '+sha[:12]
        if etp and group=='state' and effects==ref.writes(prev) and not any(
                a['name'] in ('EmailReminder','SendEmail') for a in effects):
            return 1,'same verified effects '+sha[:12]
    return None,'review'


def evaluate(files,locked):
    old=csvrows(ref.REPORT/'paired.csv')
    core={r['episode']:r for r in old}
    assert len(core)==242 and sum(int(r['etp']) for r in old)==188
    prior=defaultdict(list)
    for u,r in core.items():
        prior[u].append((ref.OUT/'traces'/(u+'.json'),r['sha'],int(r['etp'])))
    nem={}
    for r in csvrows(PAPER/'reports/apibank/independent242/episodes.csv'):
        u=r['episode']
        if r['row'].startswith('qwen_'):
            prior[u].append((paper.OUT/'episodes'/r['row']/(u+'.json'),r['sha'],int(r['etp'])))
            nem[r['row'][5:]+'/'+u]=int(r['etp'])
    oldslm=defaultdict(list)
    for r in csvrows(ROOT/'reports/apibank/episodes.csv'):
        oldslm[r['episode']].append(r)
    notes=read(REPORT/'review.json') if (REPORT/'review.json').exists() else {}
    models,requests=Counter(),set()
    pending,rows={},[]
    for key,p in files.items():
        t=read(p)
        u=p.stem
        arm=p.parent.name
        r=core[u]
        assert t['episode']==u and t['mode']==arm
        assert episode.fingerprint(t['initial'])==read(OUT/'protocol.json')['tasks'][u]
        journal=[json.loads(x)['response'] for x in (OUT/'journals'/(key+'.jsonl')).read_bytes().splitlines()]
        assert len(t['events'])==len(journal)
        for e,j in zip(t['events'],journal):
            m=e['model']
            if e['kind'] in ('next_action','screen'):
                assert m=='typesafe/jev-1.14-20261014' and 'progress' in e['state']
            else:
                assert m==(run.REVIEW if e['kind']=='review' else run.EXPERT)
            assert m==j['model'] and e['request_id']==j['id'] and j['id'] not in requests
            requests.add(j['id'])
            assert math.isclose(e['usd'],j['usage'].get('cost',j['usage'].get('cost_usd')))
            models[m]+=1
        group=r['group']
        label,reason=compare(t,group,prior[u])
        if label is None:
            label,reason=ref.grade(t,group,oldslm[u])
        if key in notes:
            assert notes[key]['sha']==locked[key]
            label,reason=notes[key]['etp'],notes[key]['reason']
            assert label in (0,1) and reason
        if label is None:
            pending[key]=dict(group=group,user=t['initial']['user'],done=ref.evidence(t),answer=t['answer'])
        edits=[e for e in t['events'] if e['kind'] in episode.ROLES and e['state']['drafts']
               and e['state']['drafts'][-1].get('verdict')=='REVISE']
        assert all(('sr_rendered' in e)==(arm=='structured') for e in edits)
        rows.append(dict(arm=arm,episode=u,group=group,family=r['family'],etp=label,reason=reason,
                    deepseek=int(r['etp']),qwen_core=int(r['qwen_etp']),nemotron=nem[key],sha=locked[key],
                    resumed=t['resumed'],edits=len(edits),rendered=sum(e.get('sr_rendered') is not None for e in edits),
                    **ref.metrics(t)))
    save(AUD/'pending.json',pending)
    save(AUD/'inspection.json',rows)
    print('Traces',len(rows),'pending',len(pending),'models',models)
    if len(rows)==484 and not pending:
        assert read(AUD/'replay.json')==locked
        report(rows,models,requests)

def paired(rows,baseline):
    import numpy as np
    delta=[r['etp']-r[baseline] for r in rows]
    w,l=delta.count(1),delta.count(-1)
    n=w+l
    p=min(1.,2*sum(math.comb(n,i) for i in range(min(w,l)+1))/2**n)
    groups=defaultdict(list)
    for r,d in zip(rows,delta):
        groups[r['family']].append(d)
    g=[groups[k] for k in sorted(groups)]
    rng=np.random.default_rng(42)
    draws=rng.integers(len(g),size=(100000,len(g)))
    stats=100*np.array(list(map(sum,g)))[draws].sum(axis=1)/np.array(list(map(len,g)))[draws].sum(axis=1)
    return dict(wins=w,losses=l,ties=len(rows)-n,delta_pp=100*(w-l)/len(rows),
                p_mcnemar=p,clusters=len(g),family_ci_pp=np.percentile(stats,[2.5,97.5]).tolist())


def report(rows,models,requests):
    summary=dict(models=models,unique_requests=len(requests))
    by_arm={arm:[r for r in rows if r['arm']==arm] for arm in ARMS}
    for arm,subset in by_arm.items():
        assert len(subset)==242
        totals={k:sum(r[k] for r in subset) for k in
                ('etp','deepseek','qwen_core','nemotron','actions','generations','route','screen','review',
                 'errors','structural','revise','escalate','edits','rendered','usd')}
        totals['edited_tasks']=sum(r['edits']>0 for r in subset)
        totals['resumed']=sum(r['resumed'] for r in subset)
        totals['paired']={k:paired(subset,k) for k in ('deepseek','qwen_core','nemotron')}
        totals['strata']={}
        for key in ['L1','L2','L3','lookup','state','mixed']:
            sub=[r for r in subset if r['episode'].startswith(key) or r['group']==key]
            totals['strata'][key]=dict(n=len(sub),etp=sum(r['etp'] for r in sub),
                                       llm=sum(r['deepseek'] for r in sub))
        summary[arm]=totals
    instr={r['episode']:r['etp'] for r in by_arm['instruction']}
    summary['structured_vs_instruction']=paired([dict(r,instruction=instr[r['episode']])
                                                  for r in by_arm['structured']],'instruction')
    meter=read(OUT/'meter.json')
    summary['ledger']=meter
    captured=sum(r['usd'] for r in rows)
    assert not meter['pending'] and math.isclose(meter['cost'],captured)
    assert captured<=run.CAP and meter['latest']>=run.FLOOR
    REPORT.mkdir(exist_ok=True,parents=True)
    with (REPORT/'paired.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    save(REPORT/'summary.json',summary)
    print('ETP',[(arm,summary[arm]['etp']) for arm in ARMS],'USD',captured)



if __name__=='__main__':
    assert __debug__
    parser=argparse.ArgumentParser()
    parser.add_argument('--replay',action='store_true')
    parser.add_argument('--follow',action='store_true')
    args=parser.parse_args()
    if args.replay:
        replay(*records(),args.follow)
    else:
        evaluate(*records())
