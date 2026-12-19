"""Produce paired API-Bank results from locked local traces without model calls."""
from pathlib import Path
from collections import Counter
import math, csv, json, hashlib, subprocess, sys

root = Path(__file__).resolve().parents[1]
run = root/'runs/apibank/etp_s42_single30_242'
aud = run/'audit'
old = root.parent/'output/apibank_etp242'
out = old.parent/'apibank_single30_242'

def load(p):
    return json.loads(p.read_bytes())

def write(name, data):
    with (out/name).open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=data[0])
        writer.writeheader()
        writer.writerows(data)

def main():
    with (old/'paired.csv').open(encoding='utf-8-sig') as f:
        prev = {x['episode']:x for x in csv.DictReader(f)}
    lock = load(aud/'locked.json')
    review = load(aud/'decisions.json')
    rows = sorted(load(aud/'checked.json'), key=lambda x:x['episode'])
    assert len(prev)==len(rows)==242 and set(lock)==set(prev)=={r['episode'] for r in rows}
    assert set(review)=={r['episode'] for r in rows if r['etp'] is None}
    paired = []
    providers = Counter()
    for r in rows:
        ep = r['episode']
        trace = run/'single'/(ep+'.json')
        assert hashlib.sha256(trace.read_bytes()).hexdigest()==lock[ep]==r['sha256']
        t = load(trace)
        assert len(t['events'])==len(t['steps'])==r['steps']<=30
        providers.update(e['provider'] for e in t['events'])
        assert all(s['action'].get('output') is not None or
                   s['action'].get('before')==s['action'].get('after') for s in t['steps'])
        assert int(prev[ep]['single'])==r['old_etp']
        if ep in review:
            assert review[ep]['sha256']==r['sha256']
            r.update(review[ep])
            r['assessment']='AI review'
        else:
            r['assessment']='identical evidence' if r['same_evidence'] else 'missing required outcome'
        assert r['etp'] in (0,1) and r['reason']
        paired.append(dict(episode=ep,single10=r['old_etp'],single30=r['etp'],
                           **{k:int(prev[ep][k]) for k in ('fixed','route_only','jev')}))
    meter = load(run/'meter.json')
    assert not (meter['inflight'] or meter['unknown'])
    assert meter['requests']==sum(providers.values())
    assert math.isclose(sum(r['cost_usd'] for r in rows),meter['cost'])
    out.mkdir(exist_ok=True,parents=True)
    write('etp_audit.csv',rows)
    write('paired.csv',paired)
    write('changed.csv',[r for r in rows if r['etp']!=r['old_etp'] or r['steps']>10 or r['old_stop']=='limit'])
    for name in ['locked.json','decisions.json']:
        (out/name).write_bytes((aud/name).read_bytes())
    source = (old/'paired_inference.py').read_text(encoding='utf-8')
    start = source.index('pairs=[')
    end = source.index('fam=[',start)
    source = source[:start]+"pairs=[('single30','single10'),('route_only','single30'),('jev','single30')]\n"+source[end:]
    script = out/'paired_inference.py'
    script.write_text(source,encoding='utf-8')
    subprocess.run([sys.executable,'-B',str(script)],check=True)
    print({k:sum(r[k] for r in paired) for k in paired[0] if k!='episode'})
    print(providers,Counter(r['assessment'] for r in rows))
    print(Counter((r['episode'][:2],r['old_etp'],r['etp']) for r in rows))

if __name__=='__main__':
    if not __debug__: raise RuntimeError('Assertions required')
    main()
