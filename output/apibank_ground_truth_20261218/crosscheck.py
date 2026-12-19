"""Independent checks for denominators and classification of offline observations."""
import csv,json,itertools,math
from pathlib import Path
from collections import Counter
from routerlab.apibank.data import build,read
from routerlab.apibank.report import summarize
out=Path(__file__).resolve().parent
def table(name):
    with (out/name).open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def write(name,rows):
    with (out/name).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,list(rows[0]));w.writeheader();w.writerows(rows)
gt={r['key']:r for r in table('ground_truth.csv')}
root=Path('runs/apibank').resolve()
_,b=build(root)
keep=[p for p in b if gt[p.key]['keep']=='1']
assert len(keep)==347 and len(set(p.episode for p in keep))==123
batch=[next(p for p in keep if p.key==key) for key in ['L1-000-002','L2-011-004','L3-100-001','L3-100-002']]
count=0
for states in itertools.product('TF?X',repeat=4):
    records={}
    for p,s in zip(batch,states):
        if s=='X':continue
        records[p.key]=dict(key=p.key,episode=p.episode,level=p.level,events=[],seconds=0,
            prediction=dict(termination='mock',drafts=[]),score=dict(correct={'T':True,'F':False,'?':None}[s],reason=s))
    r=summarize(batch,records)
    t,f,x,q=map(states.count,'TFX?')
    assert [r[k] for k in ('expected','correct','scored','missing')]==[4,t,t+f,x]
    assert r['pending_review']==[p.key for p,s in zip(batch,states) if s=='?']
    assert r['possible_accuracy']==[t/4,1-f/4]
    assert r['strict_accuracy']==(None if x+q else t/4)
    assert r['accuracy_scored']==(t/(t+f) if t+f else None)
    for l,part in ((1,states[:1]),(2,states[1:2]),(3,states[2:])):
        assert r['by_level'][l]==dict(expected=len(part),pending_review=part.count('?'),
                correct=part.count('T'),scored=part.count('T')+part.count('F'))
    count+=1
frozen={p.key:read(root/'verified_s42/replay'/(p.key+'.json')) for p in keep}
assert all(frozen[p.key]['key']==p.key and frozen[p.key]['target']==p.target for p in keep)
assert summarize(keep,frozen)['strict_accuracy']==1
summary=read(out/'checks.json')
negatives=Counter()
for vals in summary['controls'].values():negatives.update(vals)
assert negatives=={'False':2975,'None':29}
checks=table('checks.csv')
assert len(gt)==len(checks)==447
assert all(r['replay']==gt[r['key']]['replay'] and (r['keep']=='0' or r['reverse']==r['replay']=='pass') for r in checks)
probes=table('probes.csv')
equiv={'unordered_measurements','padded_name','trim_question','reversed_product','reversed_sum','extra_parentheses'}
for r in probes:
    case=r['case'];g=r['group']
    if g=='valid' and r['native_success']=='0':
        assert case=='extra_parentheses'
        review='execution_failed'
    elif case in equiv:
        assert r['equal_output']=='1' and r['score']=='argument_mismatch'
        if case=='unordered_measurements':assert r['equal_poststate']=='True'
        review='equivalent_rejected'
    elif case=='paraphrased_reminder':review='valid_deferred'
    elif g=='valid':
        assert r['score']=='pass'
        review='normalized_match'
    elif g=='invalid':
        assert r['score'] in ('needs_review','argument_mismatch')
        review='negative_deferred' if r['score']=='needs_review' else 'negative_rejected'
    else:review=g
    r['review']=review
    r['gold_status']=gt[r['key']]['status']
write('probe_review.csv',probes)
bad=[r for r in probes if r['review']=='equivalent_rejected']
assert len(bad)==25 and all(r['gold_status']=='supported' for r in bad)
boundary=table('boundary.csv')
assert sum(r['review']=='reject' for r in boundary)==29
for r in boundary:
    if r['case']=='smoke_rash':
        r.update(review='reject_execution',why='Mô tả có căn cứ, nhưng khi gọi trực tiếp công cụ báo The symptom does not exist.')
write('boundary_review.csv',boundary)
smoke=table('smoke_blind.csv')
for r in smoke:
    k,s=r['key'],r['status']
    if s=='pass':v,w='match','Khớp bước và tham số hoặc truy xuất đúng công cụ.'
    elif k=='L3-100-004' and s=='needs_review':
        v,w='accept_semantic','Cùng người nhận, cuộc gặp khách hàng, ngày giờ và Room 1. Lời nhắc khác cách diễn đạt.'
    elif k=='L2-011-005':v,w='reject_execution','Công cụ không tìm thấy mô tả triệu chứng chi tiết.'
    elif k=='L3-100-001':v,w='alternative_order','Tìm EmailReminder trước QueryMeeting. Khác thứ tự mẫu, chưa biết có hoàn thành.'
    elif k=='L3-100-003':v,w='reject','Gọi trực tiếp với to và meeting_id không thuộc schema.'
    elif k=='L3-100-005':v,w='reject','ApiName là tên mẫu, không gửi nhắc lịch thứ hai.'
    else:raise AssertionError(r)
    r.update(review=v,why=w)
assert len({r['call_sha'] for r in smoke if r['status']=='needs_review'})==1
write('smoke_review.csv',smoke)
result=dict(aggregation_cases=count,checked_replay_records=len(frozen),negatives=negatives,
            probes=len(probes),probe_review=Counter(r['review'] for r in probes),
            equivalent_rejected_by_case=Counter(r['case'] for r in bad),affected_keys=len(set(r['key'] for r in bad)),
            smoke_review=Counter(r['review'] for r in smoke))
print(result)
(out/'crosscheck.json').write_text(json.dumps(result,indent=2))
