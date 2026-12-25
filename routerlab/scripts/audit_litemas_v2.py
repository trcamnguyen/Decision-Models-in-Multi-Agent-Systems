"""Offline evidence collection. Run at routerlab. No provider or API credentials."""
import argparse
import csv
import io
import json
from contextlib import redirect_stdout
from collections import Counter
from pathlib import Path
from unittest.mock import patch
import build_experiment_matrix as history
from routerlab.litemas_v2 import SPEC, ARMS, ROOT
from routerlab.litemas_v2.apibank import dispatch
from routerlab.apibank import episode, data, structured_regeneration as sr
from routerlab.apibank.native import native
import apibank_etp242 as cohort

A=ROOT/'runs/apibank'
N=ROOT/history.N
D=ROOT/history.D
OUT=ROOT/'reports/litemas_v2'
read=data.read
rows=history.csv_rows


def sha(path):
    return data.digest(path.read_bytes())


def replay(t,key,method,router,strict,task):
    class Tape:
        def __init__(self):
            self.i=0

        def __call__(self,url,payload,headers,timeout):
            e=t['events'][self.i]
            self.i+=1
            if 'messages' in payload:
                assert payload['messages'][0]['content']==e['prompt'], 'prompt'
                assert json.loads(payload['messages'][1]['content'])==e['state'], 'chat state'
                assert payload['model']==e['model']
                return dict(model=e['model'],choices=[dict(message=dict(content=e['raw']),finish_reason=e['finish'])])
            assert payload['state']==e['state'], 'decision state'
            name,=payload['questions']
            assert name==e['kind']
            return dict(model=e['model'],answers={name:dict(choice=e['choice'])})
    tape=Tape()
    with patch.object(episode,'Environment',return_value=None if strict else history.RecordedTools(t)):
        result=dispatch(task,key,method,router,tape,strict=strict)
    assert tape.i==len(t['events'])
    for k in (['prediction'] if strict else ['answer','steps','stop']):
        assert episode.fingerprint(result[k])==episode.fingerprint(t[k]),k


def candidates(archive):
    for r in rows(ROOT/'reports/apibank/episodes.csv'):
        if r['mode'] not in ('fixed','route_only','jev'):
            continue
        m={'fixed':'Fixed','route_only':'M1','jev':'M2'}[r['mode']]
        u=r['episode']
        paths=[A/d/r['mode']/(u+'.json') for d in ('etp_s42_b30_jev114_restored','etp_s42_b30_jev114','etp_s42_v1')]
        yield 'etp',m,'' if m=='Fixed' else 'jev',u,next(p for p in paths if p.exists()),r['trace_sha256'],int(r['etp'])
    for r in rows(ROOT/'reports/apibank/jev_sr242/paired.csv'):
        if r['arm']=='structured':
            u=r['episode']
            yield 'etp','M4','jev',u,A/'etp242_jev114_qwen_sr/traces/structured'/(u+'.json'),r['sha'],int(r['etp'])
    if archive:
        for r in rows(archive/'reports/apibank/independent242/episodes.csv'):
            if r['row'] in ('qwen_progress','qwen_structured'):
                u=r['episode']
                yield ('etp','M3' if r['row']=='qwen_progress' else 'M4','nemotron',u,
                       archive/'runs/apibank/independent242_v1/episodes'/r['row']/(u+'.json'),r['sha'],int(r['etp']))
    for r in rows(A/'strict447_jev_a125/scores.csv'):
        if r['arm'] in ('A2','A5'):
            u=r['key']
            yield ('strict','M2' if r['arm']=='A2' else 'M4','jev',u,
                   A/'strict447_jev_a125/predictions'/r['arm']/(u+'.json'),r['trace_sha256'],int(r['correct']))
    for r in rows(A/'strict447_controls_v1/scores.csv'):
        if r['model']=='qwen' and r['arm']=='structured':
            u=r['key']
            yield 'strict','M4','nemotron',u,A/'strict447_sr_v1/predictions/qwen'/(u+'.json'),r['trace_sha256'],int(r['correct'])


def api(archive):
    manifest,points=data.build(A)
    assert manifest==read(ROOT/'manifests/apibank_jev_s42.json')
    points={p.key:p for p in points}
    assert len(points)==447
    batch=cohort.cohort()
    groups=read(cohort.MANIFEST)
    strata={r['episode']:r['group'] for r in rows(ROOT/'reports/apibank/episodes.csv')}
    failures=Counter()
    seen=set()
    result=[]
    with native(A) as (catalog,judge),patch.dict('os.environ',OPENROUTER_API_KEY='offline'):
        tasks={u:episode.public(ps,catalog) for u,ps in batch.items()}
        for p,m,r,u,path,h,score in candidates(archive):
            assert sha(path)==h, path
            t=read(path)
            strict=p=='strict'
            if strict:
                point=points[u]
                task=sr.visible(point,catalog)
                group='L'+str(point.level)
                source=point.episode
                assert t['key']==u
                with redirect_stdout(io.StringIO()):
                    current=judge(point,t['prediction']['call'])
                assert bool(current['correct'])==bool(score),u
            else:
                task=tasks[u]
                assert t['initial']==task and t['episode']==u
                group=strata[u]
                source=groups[u]['source']
            usage=t['events']
            ids=[e.get('request_id') for e in usage]
            assert not set(ids).intersection(seen) and len(set(ids))==len(ids) and all(ids)
            seen.update(ids)
            error=''
            try:
                replay(t,u,m,r,strict,task)
            except (AssertionError,ValueError,KeyError,IndexError) as exc:
                error=str(exc)[:70] or type(exc).__name__
                failures[p,m,r,error]+=1
            tokens=None
            if all(type(e.get(k)) is int for e in usage for k in ('input','output')):
                tokens=sum(e['input']+e['output'] for e in usage)
            pathkey=str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else 'archive/'+str(path.relative_to(archive))
            providers=sorted({str(e.get('provider')) for e in usage if e['model']==SPEC['expert']})
            result.append(dict(protocol=p,method=m,router=r,uid=u,group=group,source=source,
                               sha=h,path=pathkey,quality=score,tokens=tokens,raw_usd=sum(x['usd'] for x in usage),
                               replay_error=error,providers=providers))
            if len(result)%500==0:
                print(len(result),failures.most_common(4),flush=True)
    print('API',len(result),failures.most_common(15))
    data.save(OUT/'api_evidence.json',result)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--archive',type=Path)
    args=parser.parse_args()
    if not __debug__:
        raise RuntimeError('Assertions required')
    api(args.archive.resolve() if args.archive else None)
