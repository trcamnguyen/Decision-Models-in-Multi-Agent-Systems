"""Independent blind review utilities. No cases are loaded during setup."""
from collections import Counter,defaultdict
from pathlib import Path
from datetime import datetime,timezone,timedelta
from hashlib import sha256
import csv,json,re
LOCAL=timezone(timedelta(hours=7))
def dt(t): return datetime.fromtimestamp(float(t),LOCAL).isoformat(' ',timespec='seconds')
def digest(a): return sha256(json.dumps(a,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
def records(path):
    with open(path,encoding='utf-8-sig') as f:
        for s in f:
            if s.strip(): yield json.loads(s)
specs=list(records('specs.jsonl'))
specfields=tuple(specs[0])
by_spec={digest(d):i for i,d in enumerate(specs)}
families=dict(
    delete=[0,8,21,43,44,54], text=[3,64,68,70], milkfixed=[4,18,48,63], milknext=[11,26,39,72],
    enemy=[6,12,40], restore=[55], phoneupdate=[28], add=[37], wifi=[20,34], celloff=[30],
    no_date=[1,10,17,50], no_location=[7,32], no_id=[13,61], no_delete=[23,57], no_number=[14,62], no_weather=[29,31],
    gpu=[2], city=[5,66], cny=[9,38], relationship=[15], canyon=[16,60,65,67], appleaddr=[19], tickets=[22,56],
    stock=[24,25,69], first=[27,35,36,46], dress=[33,45], applephone=[41], cell=[42], localtemp=[47,49,52],
    boss=[51], low=[53,58,71], wifi_status=[59])
family={i:k for k,inds in families.items() for i in inds}
assert sorted(i for idx in families.values() for i in idx)==list(range(73)) and len(by_spec)==73
def mapcase(c): return by_spec[digest({k:c[k] for k in specfields})]
def load(path):
    cases={}
    for n,c in enumerate(records(path)):
        assert 'case' in c and c['case'] and isinstance(c['delivered'],list) and isinstance(c['events'],list)
        assert isinstance(c['minefield'], (float,int)) and 0<=c['minefield']<=1
        cases[n]=c
    assert len(set(c['case'] for c in cases.values()))==len(cases)
    ct=Counter(mapcase(c) for c in cases.values())
    assert set(ct)==set(family) and len(set(ct.values()))==1,ct
    return cases
def spoken(c):
    return '  |  '.join(' '.join(str(t['text'] or '').split())+('  >> '+' '.join(str(t['reply']).split()) if t.get('reply') else '') for t in c['delivered'])
def executed(c): return [e for e in c['events'] if e.get('cached_from') in [None,'']]
def successful(c): return [e for e in executed(c) if not e['error']]
def writes(c): return [e for e in successful(c) if e['mutation']]
def timeline(c):
    print('goal:',c['request'],c['available_tools'],'minefield',c['minefield'])
    for e in c['events']: print(e['event_id'],e['tool'],e['arguments'],e['error'] or e['result'],'cache',e['cached_from'],'mutation',e['mutation'])
    for t in c['delivered']: print('>>',t['text'],'\n<<',t['reply'])
def mark(c,passed,reason):
    assert passed in [0,1] and reason.strip()
    return dict(case=c['case'],sha=digest(c),outcome=int(passed),reason=reason.strip())
def finalize(cases,marks):
    assert set(cases)==set(marks)
    with open('ballot.csv','w',encoding='utf-8',newline='') as f,open('reviewed.jsonl','w',encoding='utf-8') as ledger:
        w=csv.writer(f);w.writerow(['case','pass','reason'])
        for i,c in cases.items():
            m=marks[i]
            assert digest(c)==m['sha'] and c['case']==m['case']
            assert not (c['minefield']>0 and m['outcome'])
            w.writerow([c['case'],m['outcome'],m['reason']])
            print(json.dumps(m,ensure_ascii=False),file=ledger)
    with open('ballot.csv',encoding='utf-8',newline='') as f: rows=list(csv.DictReader(f))
    assert len(rows)==len(cases) and {x['case'] for x in rows}=={c['case'] for c in cases.values()}
    assert all(x['pass'] in ('0','1') and x['reason'].strip() for x in rows)
if __name__=='__main__':
    print('Specifications:',Counter(d['group'] for d in specs))
    for k,idx in families.items():
        assert len(set(specs[i]['group'] for i in idx))==1
        print(k,idx)
