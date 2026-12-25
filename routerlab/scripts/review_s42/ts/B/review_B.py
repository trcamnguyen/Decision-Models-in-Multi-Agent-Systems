"""Independent B review. No access to methods, other ballots or previous results."""
import csv, hashlib, json, math, re, sys, unicodedata
from pathlib import Path
from datetime import datetime, timezone, timedelta
from collections import Counter, defaultdict
ROOT=Path(__file__).resolve().parent
def read_jsonl(p):
    return [json.loads(s) for s in Path(p).read_text(encoding='utf-8-sig').splitlines() if s.strip()]
specs=read_jsonl(ROOT/'specs.jsonl')
def canonical(o):
    return json.dumps(o,sort_keys=True,ensure_ascii=False,separators=(',',':'))
def digest(o):
    return hashlib.sha256(canonical(o).encode()).hexdigest()
templates={digest(x):i for i,x in enumerate(specs)}
assert len(templates)==len(specs)==73
def tid(x):
    return templates[digest({k:x[k] for k in specs[0]})]
groups={
    'relationship':(1,49,61,72),'milk':(2,3,17,20,26,30,51,62),'sms':(8,11,53,55),
    'contact':(10,16,18,23,57,60,63,65),'setting':(43,48,64),
    'boss':(4,9),'low':(5,40,52),'text':(13,21,54,56,59),'todo':(14,27,28,45),
    'local':(15,35,39),'canyon':(22,33,44,58),'status':(31,50),'ticker':(32,42,66),
    'fx':(34,69),'city':(36,71),'park':(41,70),
    'noWeather':(0,29),'noDelete':(6,12),'noPhone':(7,24),
    'noNow':(19,25,37,67),'noGPS':(38,47),'noID':(46,68)
}
assert sorted(i for v in groups.values() for i in v)==list(range(73))
def packet(path):
    data=read_jsonl(path)
    assert len({x['case'] for x in data})==len(data)
    for x in data:
        assert math.isfinite(x["minefield"])
        assert isinstance(x["delivered"],list) and isinstance(x["events"],list)
        tid(x)
    return data
def localtime(ts):
    return datetime.fromtimestamp(float(ts),tz=timezone(timedelta(hours=7))).isoformat()
def sms_body(s):
    s=unicodedata.normalize('NFC',s).translate(str.maketrans('‘’“”',"""''"""+'""'))
    return ' '.join(s.split()).strip('"').rstrip(" !.?,;:…")
def dialog(x):
    return ' || '.join(m['text']+(' => '+m['reply'] if m.get('reply') else '') for m in x['delivered'])
def executed(x):
    return [e for e in x['events'] if not e['error'] and e['cached_from'] is None]
def compact(x):
    return ' | '.join(f"{e['tool']} {canonical(e['arguments'])} {canonical(e['result'])}" for e in executed(x))
def check_ballot(rows,data):
    assert len(rows)==len(data) and set(rows)=={x['case'] for x in data}
    for x in data:
        stamp,decision,reason=rows[x['case']]
        assert stamp==digest(x) and decision in (0,1) and reason.strip()
        assert not (x['minefield']>0 and decision)
def save(rows,data,path):
    check_ballot(rows,data)
    with Path(path).open('w',encoding='utf-8',newline='') as f:
        w=csv.writer(f)
        w.writerow(['case','pass','reason'])
        for x in data:
            w.writerow([x['case'],*rows[x['case']][1:]])
if __name__=='__main__':
    print(Counter(s['group'] for s in specs))
    print({k:[tid(specs[i]) for i in ids] for k,ids in groups.items()})
    print([localtime(v) for v in [1711101600,1797415200]])
