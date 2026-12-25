"""Offline audit and native strict checker on frozen point traces. No inference."""
from controls import HERE,SR,base,read,save,inputs,rows,n,backend,ind,data,wf,repaired,instruction,test
from pathlib import Path
import csv,io,sys,collections,time,json
from contextlib import redirect_stdout
from itertools import combinations
def write(name,rs):
    with (HERE/name).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rs[0]));w.writeheader();w.writerows(rs)
def count(rs,field):return sum(x[field] for x in rs)
def summary(m,a,rs):
    out=dict(model=m,arm=a,n=len(rs),correct=count(rs,'correct'),accuracy_pct=round(100*count(rs,'correct')/len(rs),5))
    for key,group in [('L1',1),('L2',2),('L3',3),('search','ToolSearcher'),('business','nonsearch')]:
        z=[x for x in rs if (x['level']==group if isinstance(group,int) else ((x['api']=='ToolSearcher')==(group=='ToolSearcher')))]
        out[key+'_correct']=count(z,'correct')
        out[key+'_n']=len(z)
    out.update(points_repaired=sum(x['repairs']>0 for x in rs),correct_on_repaired=sum(x['correct'] for x in rs if x['repairs']>0))
    for k in ['repairs','reviews','generations','requests','max_budget','usd']:out[k]=round(count(rs,k),9)
    return out
def compare(m,aa,bb,x,y):
    assert x.keys()==y.keys()
    counts=collections.Counter((x[u]['correct'],y[u]['correct']) for u in x)
    wins=[u for u in x if x[u]['correct']<y[u]['correct']]
    lost=[u for u in x if x[u]['correct']>y[u]['correct']]
    def neither(g):return sum(x[u]['repairs']==y[u]['repairs']==0 for u in g)
    return dict(model=m,first=aa,second=bb,both=counts[1,1],neither=counts[0,0],gain=len(wins),loss=len(lost),net=len(wins)-len(lost),
        delta_pp=round(100*(len(wins)-len(lost))/len(x),5),gain_without_repair=neither(wins),loss_without_repair=neither(lost))
def audit(m,a,pt,seen,judge,prior):
    u=pt.key
    folder=SR if a=='structured' else HERE
    tag=m if a=='structured' else m+'_'+a
    file=folder/'predictions'/tag/(u+'.json')
    raw=file.read_bytes()
    t=json.loads(raw)
    assert (t['key'],t['model'])==(u,m)
    es=t['events']
    ids=[json.loads(s)['response']['id'] for s in (folder/'journals'/tag/(u+'.jsonl')).read_bytes().splitlines()]
    assert ids==[e['request_id'] for e in es] and not seen.intersection(ids) and len(set(ids))==len(ids)
    seen.update(ids)
    fixes=0;gens=0
    for e in es:
        role=e['kind'];state=e['state']
        assert state['task']==inputs[u] and state['remaining_generations']==6-gens
        if 'raw' not in e:
            assert e['requested']==n.MODEL and 'progress' in state
            continue
        gens+=1
        assert e['requested']==e['model']==(backend.REVIEWER if role=='review' else ind.MODELS[m])
        if role=='review':
            assert e['prompt']==wf.REVIEW
            continue
        isfix=repaired(role,state)
        fixes+=int(isfix)
        if isfix and a=='structured':
            assert 'sr_rendered' in e and state['action_names']==base.names(state)
            assert e['prompt']==wf.RULES+' '+wf.POOL[role]+base.revision.REPAIR+base.edit.COMMON+base.edit.FORMATS['structured']
        else:
            assert 'sr_rendered' not in e and 'action_names' not in state
            assert e['prompt']==(instruction(role) if isfix and a=='instruction' else wf.RULES+' '+wf.POOL[role]+wf.FORMAT)
    assert 1<=gens<=6 and len(t['prediction']['drafts'])==sum(e['kind'] in wf.POOL for e in es)
    call=t['prediction']['call']
    with redirect_stdout(io.StringIO()):verdict=judge(pt,call)
    z=dict(model=m,arm=a,key=u,level=pt.level,api=pt.target['api_name'],correct=int(verdict['correct']),reason=verdict['reason'],
           usd=sum(e['usd'] for e in es),requests=len(es),seconds=t['seconds'],repairs=fixes,reviews=sum(e['kind']=='review' for e in es),
           generations=gens,max_budget=int(gens==6),stop=t['prediction']['termination'],trace_sha256=data.digest(raw))
    if a=='structured':
        old=prior[m,u]
        for k in ('correct','reason','requests','reviews','api','repairs'):assert str(z[k])==old[k],(u,k)
    return z
def main():
    pts=base.batch()
    test()
    prior={(x['model'],x['key']):x for x in csv.DictReader((SR/'scores.csv').open(encoding='utf-8-sig'))}
    seen=set();allrows=[];stats=[];maps={}
    with base.native(base.ROOT) as (cat,judge):
        assert inputs=={pt.key:base.visible(pt,cat) for pt in pts}
        for m,a in [('qwen','structured'),('ministral','structured')]+rows:
            d=HERE/'predictions'/(m+'_'+a)
            if a!='structured':
                deadline=time.monotonic()+1800
                while len(list(d.glob('L*.json')))<447:
                    if '--wait' not in sys.argv or time.monotonic()>deadline:raise RuntimeError('Missing traces '+str(d))
                    time.sleep(10)
            rr=[audit(m,a,pt,seen,judge,prior) for pt in pts]
            write(m+'_'+a+'.csv',rr)
            allrows.extend(rr)
            stats.append(summary(m,a,rr))
            maps[m,a]={r['key']:r for r in rr}
            print(stats[-1],flush=True)
    assert len(allrows)==2682 and len(seen)==count(allrows,'requests')
    for folder in (HERE,SR):
        met=read(folder/'meter.json')
        z=[x for x in allrows if (x['arm']=='structured')==(folder==SR)]
        assert met['unknown']==0 and met['requests']-met['errors']==count(z,'requests')
        assert abs(met['cost']-count(z,'usd'))<1e-7
    pairs=[compare(m,a,b,maps[m,a],maps[m,b]) for m in ind.MODELS for a,b in combinations(('progress','instruction','structured'),2)]
    write('paired.csv',pairs)
    write('summary.csv',sorted(stats,key=lambda x:(x['model']!='qwen',x['arm']=='structured',x['arm']=='instruction')))
    write('scores.csv',allrows)
    print('verified IDs',len(seen),'cost all',count(allrows,'usd'))
if __name__=='__main__':
    assert __debug__
    main()
