"""Offline scoring, --wait can overlap collection. Reuses frozen B3/B5 records."""
from experiment import *
import score as old
from collections import Counter
assert Path(old.__file__).resolve().parent==CONTROL
def wait_for(check,label):
    end=time.monotonic()+(1200 if '--wait' in sys.argv else 0)
    while not check():
        if time.monotonic()>end:raise RuntimeError('Incomplete '+label)
        time.sleep(5)
def audit(a,p,seen,judge):
    u=p.key
    raw=path(a,u).read_bytes()
    t=json.loads(raw)
    assert (t['key'],t['model'])==(u,'qwen')
    es=t['events']
    jr=[json.loads(s) for s in (OUT/'journals'/a/(u+'.jsonl')).read_bytes().splitlines()]
    ids=[entry['response']['id'] for entry in jr]
    assert ids==[e['request_id'] for e in es] and not seen.intersection(ids) and len(set(ids))==len(ids)
    seen.update(ids)
    fixes=gens=0
    for e,j in zip(es,jr):
        role=e['kind'];state=e['state']
        assert j['requested']==e['requested'] and j['response']['model']==e['model']
        assert state['task']==inputs[u] and state['remaining_generations']==6-gens
        if 'raw' not in e:
            assert role in ('screen','next_action') and e['requested']==n.MODEL and 'progress' in state
            assert e['model'].startswith(n.MODEL)
            continue
        gens+=1
        assert 'progress' not in state and e['requested']==e['model']==(backend.REVIEWER if role=='review' else ind.MODELS['qwen'])
        if role=='review':
            assert e['prompt']==wf.REVIEW
            continue
        fix=c.repaired(role,state)
        fixes+=int(fix)
        if fix and a=='structured':
            assert 'sr_rendered' in e and state['action_names']==base.names(state)
            assert e['prompt']==wf.RULES+' '+wf.POOL[role]+base.revision.REPAIR+base.edit.COMMON+base.edit.FORMATS['structured']
        else:
            assert 'sr_rendered' not in e and 'action_names' not in state
            assert e['prompt']==wf.RULES+' '+wf.POOL[role]+NEW
    pred=t['prediction']
    assert 1<=gens<=6 and len(pred['drafts'])==sum(e['kind'] in wf.POOL for e in es)
    call=pred['call']
    with redirect_stdout(io.StringIO()):v=judge(p,call)
    return dict(model='qwen',arm=a,key=u,level=p.level,api=p.target['api_name'],correct=int(v['correct']),reason=v['reason'],
           usd=sum(e['usd'] for e in es),requests=len(es),seconds=t['seconds'],repairs=fixes,reviews=sum(e['kind']=='review' for e in es),
           generations=gens,max_budget=int(gens==6),stop=pred['termination'],trace_sha256=data.digest(raw),**flags(pred))
def flags(pred):
    first=pred['drafts'][0]['call']
    final=pred['call'] or ''
    return dict(first_ApiName=int(first.startswith('[ApiName(')),final_ApiName=int(final.startswith('[ApiName(')),
                example_in_final=int('FindBook(' in final),example_any=int(any('FindBook(' in d['call'] for d in pred['drafts'])))
def write(name,rows):
    with (OUT/(name+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def main():
    pts=base.batch()
    test()
    assert protocol()==read(OUT/'spec.json')
    seen=set();scores=[];maps={};stats=[]
    with base.native(DATA) as (cat,judge):
        assert inputs=={pt.key:base.visible(pt,cat) for pt in pts}
        for a in ARMS:
            print('Checker ready',a,flush=True)
            wait_for(lambda:len(list((OUT/'predictions'/a).glob('L*.json')))==447,a)
            rr=[audit(a,p,seen,judge) for p in pts]
            print(old.summary('qwen',a,rr),flush=True)
            scores.extend(rr)
            maps[a]={r['key']:r for r in rr}
    assert len(scores)==894 and len(seen)==sum(r['requests'] for r in scores)
    wait_for(lambda:not read(OUT/'meter.json')['inflight'],'ledger')
    ledger=read(OUT/'meter.json')
    assert not ledger['unknown'] and ledger['requests']-ledger['errors']==len(seen)
    assert abs(ledger['cost']-sum(r['usd'] for r in scores))<1e-7 and ledger['cost']<=CAP
    write('scores',scores)
    previous=list(csv.DictReader((CONTROL/'scores.csv').open(encoding='utf-8-sig')))
    for a,b in [('progress','B3'),('structured','B5')]:
        prior=CONTROL/'predictions/qwen_progress' if a=='progress' else base.HERE/'predictions/qwen'
        records={}
        for r in previous:
            if r['model']!='qwen' or r['arm']!=a:continue
            raw=(prior/(r['key']+'.json')).read_bytes()
            assert data.digest(raw)==r['trace_sha256']
            trace=json.loads(raw)
            assert not seen.intersection(e['request_id'] for e in trace['events'])
            assert maps[a][r['key']]['api']==r['api']
            for key in ('level','correct','reviews','repairs','generations','max_budget','requests'):r[key]=int(r[key])
            r['usd']=float(r['usd'])
            r.update(flags(trace['prediction']))
            records[r['key']]=r
        assert len(records)==447
        maps[b]=records
    group={k for k,r in maps['B3'].items() if r['first_ApiName'] and r['level']==3}
    assert len(group)==44 and group=={k for k,r in maps['B5'].items() if r['first_ApiName'] and r['level']==3}
    for a in ('B3','progress','B5','structured'):
        m=maps[a];rr=list(m.values())
        stat=old.summary('qwen',a,rr)
        stat.update(old44_correct=sum(m[k]['correct'] for k in group),other403_correct=sum(r['correct'] for k,r in m.items() if k not in group),
                    L3_first_literal=sum(r['first_ApiName'] for r in rr if r['level']==3),L3_final_literal=sum(r['final_ApiName'] for r in rr if r['level']==3),
                    example_final=sum(r['example_in_final'] for r in rr),example_any=sum(r['example_any'] for r in rr),
                    wrong_name=sum(r['reason']=='wrong_name' for r in rr),wrong_format=sum(r['reason']=='invalid_format' for r in rr))
        stats.append(stat)
        print(a,stat['correct'],stat['old44_correct'],stat['other403_correct'],stat['example_final'])
    write('summary',stats)
    pairs=[old.compare('qwen',a,b,maps[a],maps[b]) for a,b in [('B3','progress'),('B5','structured'),('progress','structured'),('B3','B5')]]
    write('paired',pairs)
    print('checked IDs',len(seen),ledger['cost'])
if __name__=='__main__':main()
