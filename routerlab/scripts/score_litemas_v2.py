"""Score only locked outputs. ETP labels remain separate from the controller."""
import json
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from collections import defaultdict
from routerlab.apibank.native import native
from routerlab.apibank import data, structured_regeneration
from routerlab.litemas_v2 import ROOT, SPEC
from routerlab.litemas_v2.analysis import contrasts,holm,paired


def locked(directory):
    expected=data.read(directory/'locked.json')
    if not {'attempt.json','trace.json'}<=set(expected):
        raise ValueError('Missing records')
    for name,sha in expected.items():
        if Path(name).name!=name or data.digest((directory/name).read_bytes())!=sha:
            raise ValueError('Changed evidence')
    ctx=data.read(directory/'attempt.json')['ledger']['context']
    return ctx,data.read(directory/'trace.json'),expected


def strict_scores(directories):
    manifest,points=data.build(ROOT/'runs/apibank')
    if manifest!=data.read(ROOT/'manifests/apibank_jev_s42.json') or len(points)!=447:
        raise ValueError('Strict reference drift')
    outputs={}
    arms=set()
    for directory in directories:
        context,trace,hashes=locked(directory)
        key=context['task']
        arms.add((context['run'],context['router'],context['method'],context['seed']))
        if key in outputs or context['benchmark']!='strict' or context['phase']!='main':
            raise ValueError('Wrong or duplicated prediction')
        outputs[key]=trace,hashes['trace.json']
    if len(arms)!=1 or set(outputs)!={p.key for p in points}:
        raise ValueError('Incomplete or mixed Strict row')
    results=[]
    with native(ROOT/'runs/apibank') as (catalog,judge):
        for point in points:
            trace,sha=outputs[point.key]
            if trace['events'][0]['state']['task']!=structured_regeneration.visible(point,catalog):
                raise ValueError('Input drift')
            with redirect_stdout(StringIO()):
                score=judge(point,trace['prediction']['call'])
            results.append(dict(uid=point.key,source_id=point.episode,quality=int(score['correct']),
                                reason=score['reason'],sha=sha))
    return results


def sandbox_score(directory):
    ctx,t,files=locked(directory)
    if ctx['benchmark']!='toolsandbox' or 'evaluation.json' not in files:
        raise ValueError('Missing native evaluation')
    evaluation=data.read(directory/'evaluation.json')
    if t['task_id']!=ctx['task'] or evaluation['task_id']!=ctx['task']:
        raise ValueError('Mismatched trajectory')
    return {k:evaluation['metrics'][k] for k in ('similarity','milestone_similarity','minefield_similarity')}


def resolve(labels_a,labels_b,third):
    if labels_a.keys()!=labels_b.keys() or not labels_a:
        raise ValueError('Two independent ratings required')
    disagreements={k for k in labels_a if labels_a[k]!=labels_b[k]}
    if disagreements!=third.keys() or any(v not in (0,1) for d in (labels_a,labels_b,third) for v in d.values()):
        raise ValueError('Adjudicate exactly the disagreements')
    return {**labels_a,**third}


def infer(protocol,rows,metric):
    """Withhold incomplete contrast families rather than reduce their Holm denominator."""
    grouped=defaultdict(list)
    for r in rows:
        if r['protocol']==protocol:
            grouped[r['method'],r['router']].append(r)
    families=defaultdict(list)
    for rq,left,right in contrasts(protocol):
        families[rq].append((left,right))
    out={}
    for rq,tests in families.items():
        if any(len({x['uid'] for x in grouped[arm]})!=SPEC['units'][protocol] or
               any(x.get(metric) is None for x in grouped[arm]) for test in tests for arm in test):
            out[rq]=None
            continue
        stats=[dict(left=l,right=r,**paired(grouped[l],grouped[r],metric,strict=protocol=='strict'))
               for l,r in tests]
        for row,p in zip(stats,holm([z['p'] for z in stats])):
            row['p_holm']=p
        out[rq]=stats
    return out
