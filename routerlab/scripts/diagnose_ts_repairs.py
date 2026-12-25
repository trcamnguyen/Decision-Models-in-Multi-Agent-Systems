"""Read-only analysis of ToolSandbox decision and repair failures. No model calls."""
import csv
import json
import hashlib
from collections import Counter
from pathlib import Path
from jsonschema import Draft202012Validator
from routerlab.litemas_v2.toolsandbox import decode
from routerlab.toolsandbox.parsing import OUTCOME_ARTIFACT_SCHEMA
from routerlab.apibank.workflow import parse_review
from routerlab.litemas_v2.analysis import paired

ROOT=Path(__file__).resolve().parents[1]
SRC=ROOT/'runs/litemas_v2'
DEST=ROOT/'reports/toolsandbox_sr_audit'
TEST=ROOT/'runs/toolsandbox/native-systems/paired-s42/manifests/test.json'
def read(p):
    return json.loads(p.read_bytes())
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def export(name,rows):
    path=DEST/(name+'.csv')
    with path.open('w',encoding='utf-8-sig',newline='') as out:
        w=csv.DictWriter(out,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

def inspect(base,episodes,repairs,issues,reviews):
    ids={i['task_id'] for i in read(TEST)['episodes']}
    assert sha(TEST)==read(base/'protocol.json')['test']
    data=list(csv.DictReader((base/'reports/episodes.csv').open(encoding='utf-8-sig')))
    assert len(data)==len(set((r['arm'],r['task']) for r in data))==read(base/'protocol.json')['episodes']
    for arm in {r['arm'] for r in data}:
        assert {r['task'] for r in data if r['arm']==arm}==ids and len(ids)==73
    for row in data:
        arm,uid=row['arm'],row['task']
        if arm[:2] not in ('M2','M3','M4'):continue
        d=base/'episodes'/arm/uid
        if (d/'resumed/locked.json').exists():d=d/'resumed'
        hashes=read(d/'locked.json')
        assert all(sha(d/k)==h for k,h in hashes.items())
        assert hashes['trace.json']==row['sha']
        t=read(d/'trace.json')
        assert t['task_id']==uid
        err=next((z['executor_error'] for z in t['trajectory'] if 'executor_error' in z),{})
        assert err.get('type','')==row['error']
        f=t['framework']
        assert f['sr']==arm.startswith('M4')
        checks=f['checks']
        screen=[x for x in f['decisions'] if x['stage']=='screen']
        assert len(screen)==len(checks)
        info=dict(arm=arm,task=uid,group=row['group'],etp=int(row['etp']),similarity=row['similarity'],sha=row['sha'])
        item=dict(**info,termination=row['termination'],error=row['error'],checks=len(checks),
                  escalated=0,revised=0,sr_attempts=0,sr_invalid=0,category='',release='',status='')
        if err:
            assert t['termination_reason']=='executor_error'
        for i,c in enumerate(checks):
            assert c['choice']==screen[i]['choice']
            outcome=''
            if c['choice']=='ESCALATE':
                item['escalated']+=1
                try:
                    outcome,_=parse_review(c['review_raw'])
                    if outcome=='REVISE':item['revised']+=1
                except ValueError as exc:
                    assert str(exc)==err['message']=='Invalid verdict' and i==len(checks)-1
                    outcome='invalid_verdict'
                    obj=json.loads(c['review_raw'])
                    item['category']='worker_fields_in_review' if set(obj)==set(OUTCOME_ARTIFACT_SCHEMA['required']) else 'other_review'
                    item['status']=obj.get('status','')
                reviews.append(dict(**info,index=i,role=c['proposal']['author'],verdict=outcome,after_sr=int('sr_raw' in c)))
            if 'sr_raw' not in c:continue
            assert i>0 and parse_review(checks[i-1]['review_raw'])[0]=='REVISE'
            assert checks[i-1]['proposal']['author']==c['proposal']['author']
            item['sr_attempts']+=1
            raw=c['sr_raw']
            payload=json.loads(raw)
            failed=bool(c['sr_error'])
            category='valid'
            if failed:
                item['sr_invalid']+=1
                if payload.get('type')=='response' and set(payload)=={'type','content'}:
                    category='plain_content'
                    try:json.loads(payload['content'])
                    except json.JSONDecodeError:pass
                    else:raise AssertionError('not plain content')
                elif set(payload)==set(OUTCOME_ARTIFACT_SCHEMA['required']):
                    category='bare_report'
                elif payload.get('type')=='response':category='mixed_fields'
                elif payload.get('type')=='tool_calls':category='tool_schema'
                else:category='other'
                if category!='tool_schema':
                    try:decode(raw,[],0,i)
                    except ValueError as exc:assert type(exc).__name__+': '+str(exc)[:120]==c['sr_error']
                    else:raise AssertionError('decoder did not reject')
            terminal=i==len(checks)-1 and item['error']=='InvalidRepair'
            release=c['choice'] if c['choice']=='PASS' else outcome
            if terminal:
                assert failed and err['message']==c['sr_error'] and release in ('PASS','ACCEPT')
                item.update(category=category,release=release)
            progress=screen[i]['progress'] or {}
            repairs.append(dict(**info,index=i,role=c['proposal']['author'],category=category,
                terminal=int(terminal),screen=c['choice'],release=release,
                previous_tool_draft=int(bool(checks[i-1]['proposal']['calls'])),
                schema_valid=progress.get('schema_valid'),progress_error=progress.get('error_type'),
                direct_report_schema=int(Draft202012Validator(OUTCOME_ARTIFACT_SCHEMA).is_valid(payload)),
                raw_digest=hashlib.sha256(raw.encode()).hexdigest()))
        if err:
            assert item['category'],(arm,uid,err)
            a=read(d/'attempt.json')
            role='expert' if err['type']=='InvalidRepair' else 'review'
            raw=checks[-1]['sr_raw' if role=='expert' else 'review_raw']
            seq=[l for l in a['ledger']['attempts'] if l['used']]
            assert len(seq)==len(a['responses'])
            l,r=next((l,r) for l,r in reversed(list(zip(seq,a['responses']))) if l['role']==role)
            choice=r['choices'][0]
            assert l['request_id']==r['id'] and l['actual']==r['model']
            assert choice['finish_reason']=='stop' and choice['message']['content'].strip()==raw.strip()
            item['failed_role']=role
            item['failed_model']=l['actual']
            item['finish_reason']=choice['finish_reason']
            issues.append(item)
        else:
            item.update(failed_role='',failed_model='',finish_reason='')
        episodes.append(item)

def main():
    DEST.mkdir(exist_ok=True,parents=True)
    episodes,repairs,issues,reviews=[],[],[],[]
    inspect(SRC/'ts_option2_s42',episodes,repairs,issues,reviews)
    assert len(issues)==162 and sum(x['terminal'] for x in repairs)==129
    if (SRC/'ts_m3_s42/reports/results.csv').exists():
        inspect(SRC/'ts_m3_s42',episodes,repairs,issues,reviews)
    for name,records in [('issues',issues),('repairs',repairs),('reviews',reviews),('episodes',episodes)]:
        export(name,records)
    summary=[]
    pairs=[]
    for arm in sorted({x['arm'] for x in episodes}):
        z=[x for x in episodes if x['arm']==arm]
        summary.append(dict(arm=arm,n=len(z),passed=sum(x['etp'] for x in z),
            similarity=sum(float(x['similarity']) for x in z)/len(z),
            invalid_repair=sum(x['error']=='InvalidRepair' for x in z),
            invalid_verdict=sum(x['error']=='ValueError' for x in z),
            **{k:sum(x[k] for x in z) for k in ('checks','escalated','revised','sr_attempts','sr_invalid')}))
    for router in ('jev','nemotron','gemini','deepseek'):
        for left,right in (('M2','M4'),('M2','M3'),('M3','M4')):
            a,b=[{x['task']:x for x in episodes if x['arm']==m+'_'+router} for m in (left,right)]
            if not a or not b:continue
            assert a.keys()==b.keys()
            z=paired(*[[dict(uid=k,source_id=k,quality=v['etp']) for k,v in cell.items()] for cell in (a,b)],'quality')
            losses=[k for k in a if a[k]['etp']>b[k]['etp']]
            pairs.append(dict(router=router,left=left,right=right,wins=z['wins'],losses=z['losses'],ties=z['ties'],
                 delta_pp=z['delta']*100,raw_p=z['p'],loss_with_invalid_repair=sum(b[k]['error']=='InvalidRepair' for k in losses),
                 loss_with_invalid_verdict=sum(b[k]['error']=='ValueError' for k in losses)))
    export('summary',summary)
    export('pairs',pairs)
    print(len(episodes),len(issues),len(repairs),len(reviews))
    print(Counter(x['category'] for x in issues))
    print(Counter((x['category'],x['schema_valid']) for x in repairs if x['terminal']))
    print('schema compliant bare',sum(x['terminal']*x['direct_report_schema'] for x in repairs))
if __name__=='__main__':
    main()
