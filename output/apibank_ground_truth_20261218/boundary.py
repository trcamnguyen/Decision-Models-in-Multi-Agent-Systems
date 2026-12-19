"""Probe the frozen scorer and collect the cases it defers, without writing to runs."""
from pathlib import Path
import csv, json
from routerlab.apibank.data import build,read
from routerlab.apibank.native import native
from routerlab.apibank.validated import Validated,cohort,render,parse
from validate_apibank import mutations
root=Path('runs/apibank').resolve()
out=Path(__file__).resolve().parent
_,points=build(root)
keep=cohort(points,read(Path('configs/apibank/quarantine.json')))
rows=[]
def record(p,case,verdict,fields,decision,why):
    rows.append(dict(key=p.key,api=p.target['api_name'],case=case,fields=fields,score=verdict['reason'],review=decision,why=why))
with native(root) as (catalog,_):
    judge=Validated(catalog)
    for p in keep:
        name=p.target['api_name']
        a=p.target['result']['input']
        if set(a)&{'content','meeting_topic','subject'}:
            for case,call in mutations(p,'unused'):
                if case not in ('changed_field','wrong_message'): continue
                v=judge(p,call)
                if v['correct'] is None:
                    fields=v['differing_fields']
                    if case=='changed_field':
                        assert all(parse(call)[1][x]=='unrelated' for x in fields)
                        reason='Thay nội dung có nghĩa bằng unrelated, không còn đúng yêu cầu.'
                    else:
                        assert 'cancelled' in parse(call)[1]['content']
                        reason='Thông báo hủy thay vì nhắc lịch.'
                    record(p,case,v,','.join(fields),'reject',reason)
        if name=='QueryHistoryToday':
            v=judge(p,render(name,dict(date='2099-'+a['date'])))
            record(p,'2099',v,'date','year_conflict' if int(p.episode[3:]) in (25,42) else 'unsupported_year','Bộ mô phỏng bỏ năm khi truy vấn. Phải xét riêng năm nếu người dùng yêu cầu.')
        if p.key=='L1-072-010':
            v=judge(p,render(name,dict(a,adult_count=4)))
            result=judge.manager(p).api_call(name,**dict(a,adult_count=4))
            assert result['exception'] is None
            record(p,'total_adults',v,'adult_count','plausible','Hai người mỗi phòng, hai phòng. Công cụ chấp nhận tổng cộng bốn người.')
        if p.key=='L2-011-005':
            raw=read(root/'smoke/single'/(p.key+'.json'))['prediction']['call']
            v=judge(p,raw)
            r=judge.manager(p).api_call(name,**parse(raw)[1])
            print('rash',r['exception'],str(r['output'])[:80],r['output']==p.target['result']['output'])
            record(p,'smoke_rash',v,'symptom','inspect','Mô tả ban đỏ chi tiết từ người dùng, cần xét khả năng tra cứu.')
        if p.key=='L3-100-001':
            print('email retrieval', judge(p,render(name,dict(keywords='email')))['result']['output']['name'])
assert sum(r['score']=='needs_review' for r in rows)==29
with (out/'boundary.csv').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.DictWriter(f,list(rows[0]));w.writeheader();w.writerows(rows)
print([r['score'] for r in rows if r['case']=='2099'])
