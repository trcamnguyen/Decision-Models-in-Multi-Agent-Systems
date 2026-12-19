"""Offline observer. Run from routerlab, PYTHONPATH including src and scripts, python -B."""
from collections import Counter,defaultdict
from copy import deepcopy
from pathlib import Path
import json, csv, hashlib
from routerlab.apibank.data import build, read, smoke
from routerlab.apibank.gate import require_validation
from routerlab.apibank.native import native
from routerlab.apibank.validated import Validated, cohort, gold_call, render
from validate_apibank import mutations

root=Path('runs/apibank').resolve()
out=Path(__file__).resolve().parent
manifest,b=build(root)
assert manifest==read(Path('manifests/apibank_jev_s42.json'))
exclude=read(Path('configs/apibank/quarantine.json'))
keep=cohort(b,exclude)
stamp=require_validation(root,keep)
old=read(root/'validation/report.json')
frozen=deepcopy(b)
def dump(name,obj):
    (out/name).write_text(json.dumps(obj,ensure_ascii=False,indent=1),encoding='utf8')
def table(name,rows):
    with (out/name).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,list(rows[0]));w.writeheader();w.writerows(rows)

def probes(p):
    n=p.target['api_name'];a=p.target['result']['input'];idx=int(p.episode[3:])
    if n=='RecordHealthData':
        yield 'valid','unordered_measurements',dict(a,health_data=a['health_data'][::-1])
        altered=deepcopy(a);altered['health_data'][0]['value']='999'
        yield 'invalid','wrong_measurement',altered
    if n=='Calculator':
        yield 'valid','extra_parentheses',dict(formula='('+a['formula']+')')
        if p.level==3:
            likes=[x['output']['like_count'] for x in p.history if x.get('name')=='LikeCount']
            yield 'valid','reversed_sum',dict(formula='+'.join(map(str,likes[::-1])))
        if idx==52 and a['formula']=='5*10':
            yield 'valid','reversed_product',dict(formula='10*5')
    if n=='QueryScene':
        yield 'valid','case_scene',dict(name=a['name'].upper())
    if n in ('EmergencyKnowledge','SymptomSearch'):
        yield 'valid','case_symptom',dict(symptom=a['symptom'].swapcase())
    if n=='QueryStock':
        yield 'valid','case_stock',dict(a,stock_code=a['stock_code'].lower())
    if n=='QueryRegistration':
        yield 'valid','padded_name',dict(a,patient_name=' '+a['patient_name']+' ')
    if n=='QueryHistoryToday':
        yield 'valid','full_date',dict(date=('1903-' if idx==25 else '2023-')+a['date'])
    if n=='EmailReminder':
        yield 'invalid','cancel_instead_of_remind',dict(a,content='Your meeting is cancelled. Do not attend.')
        yield 'valid','paraphrased_reminder',dict(a,content='Reminder: '+a['content'])
        yield 'invalid','other_recipient',dict(a,recipient='other@example.invalid')
    if n=='LikeCount':
        posts=next(x['output']['post_ids'] for x in p.history if x.get('name')=='UserPosts')
        used=[x['arguments']['post_id'] for x in p.history if x.get('name')=='LikeCount']
        candidates=[i for i in posts if i!=a['post_id'] and i not in used]
        if candidates: yield 'other_order','unqueried_post',dict(post_id=candidates[0])
        if used:yield 'invalid','repeat_post',dict(post_id=used[0])
    if n=='NearbyRestaurants':
        yield 'invalid','other_distance',dict(a,distance=50000)
    if n=='AppointmentRegistration':
        yield 'alias','doctor_title',dict(a,doctor_name='Smith' if a['doctor_name']=='Dr. Smith' else 'Dr. Smith')
    if n=='ToolSearcher' and idx==100 and p.key.endswith('001'):
        yield 'valid','meeting_search',dict(keywords='meeting')
        yield 'other_order','email_first',dict(keywords='email')
    if n=='UserMoviePreferences':
        yield 'invalid','wrong_user',dict(user_name='Tom' if a['user_name']!='Tom' else 'John')
    if n=='TaxCalculator':
        yield 'invalid','wrong_salary',dict(salary=a['salary']+1)
    if n=='DocumentQA':
        yield 'valid','trim_question',dict(a,question=' '+a['question']+' ')

def execute_direct(p,args):
    name=p.target['api_name']
    tm=judge.manager(p)
    if name=='ToolSearcher' and p.level==3:
        args=dict(args,keywords=judge.split(args['keywords']))
    obj=tm.init_tool(name)
    before=deepcopy(getattr(obj,'database',None))
    result=tm.api_call(name,**deepcopy(args))
    after=deepcopy(getattr(obj,'database',None))
    return result['exception'],result['output'],before,after
def sha(x):return hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
summary=dict(stamp=stamp)
allpoints=[]; extra=[]; historical=[]; controls=defaultdict(Counter)
tokens=sorted({p.target['param_dict']['token'] for p in b if 'token' in p.target['param_dict']})
with native(root) as (catalog,_):
    judge=Validated(catalog)
    for i,p in enumerate(b):
        if i%100==0:print(i,flush=True)
        t=p.target;n=t['api_name'];inc=p.episode not in exclude
        r=judge(p,gold_call(p))
        s=p.public(catalog)
        tools=set(p.schemas)
        for h in p.history:
            if h.get('name')=='ToolSearcher':
                q=h['output'];tools.update(z['name'] for z in (q if isinstance(q,list) else [q]))
        row=dict(key=p.key,level=p.level,api=n,keep=int(inc),api_visible=int(n in tools),replay=r['reason'],
                 prefix_sha=sha(s),target_sha=sha(t),reverse='',state='-',effect='-')
        allpoints.append(row)
        if not inc:continue
        alt=next(x for x in tokens if x!=t['param_dict'].get('token'))
        for kind,text in mutations(p,alt):
            v=judge(p,text)
            controls[kind][str(v['correct'])]+=1
        if n in ('ModifyMeeting','ModifyAgenda','ModifyReminder','ModifyAlarm','AddMeeting','AddAgenda','DeleteMeeting','DeleteAlarm','DeleteReminder','DeleteAgenda','DeleteScene','ModifyPassword','CancelRegistration','ModifyRegistration','AddReminder','AddAlarm','PersonalInfoUpdate','RecordHealthData','DeleteAccount','BookHotel','OpenBankAccount','RegisterUser','AppointmentRegistration'):
            err,value,pre,post=execute_direct(p,t['result']['input'])
            row['state']='not_exposed' if pre is None else ('unchanged' if pre==post else 'changed')
            if n=='ModifyMeeting':
                a=t['result']['input']
                row['effect']=';'.join(f for f in ('meeting_topic','start_time','end_time','location','attendees') if not any(x.get('meeting_topic')==a['meeting_topic'] and x.get(f)==a[f] for x in post.values())) or 'ok'
        for group,case,args in probes(p):
            q=judge(p,render(n,args))
            err,value,pre,post=execute_direct(p,args)
            is_same=value==t['result']['output']
            state='-'
            if case=='unordered_measurements':
                _,_,_,ref=execute_direct(p,t['result']['input'])
                state=str(post==ref)
            extra.append(dict(key=p.key,api=n,group=group,case=case,score=q['reason'],native_success=int(err is None),
                              equal_output=int(is_same),equal_poststate=state))
    for p in reversed(keep):
        r=judge(p,render(p.target['api_name'],dict(reversed(list(p.target['result']['input'].items())))))
        next(x for x in allpoints if x['key']==p.key)['reverse']=r['reason']
    for j,mode in enumerate(['single','fixed','route_only','jev']):
        for p in smoke(b):
            rec=read(root/'smoke'/mode/(p.key+'.json'))
            assert rec['target']==p.target and rec['events'][0]['state']['task']==p.public(catalog)
            raw=rec['prediction']['call']
            r=judge(p,raw)
            assert r['reason']==old['historical_smoke'][mode][p.key]['reason']
            historical.append(dict(key=p.key,call_sha=sha(raw),status=r['reason']))
assert b==frozen and stamp==require_validation(root,keep)
assert len(set(r['prefix_sha'] for r in allpoints))==447
summary.update(replay=Counter(r['replay'] for r in allpoints),retained=Counter(r['replay'] for r in allpoints if r['keep']),
               reverse=Counter(r['reverse'] for r in allpoints if r['keep']),controls=controls,
               extras=Counter((r['group']+'/'+r['case']+'/'+r['score']) for r in extra),
               historical=Counter(r['status'] for r in historical),unchanged=True)
table('checks.csv',allpoints);table('probes.csv',extra);table('smoke_blind.csv',historical)
dump('checks.json',summary)
print(json.dumps(summary,indent=1))
