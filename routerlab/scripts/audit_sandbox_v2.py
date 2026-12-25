"""Validate historical ToolSandbox public/private pairs, policies and group labels."""
import json
from collections import Counter
from audit_litemas_v2 import history,read,rows,sha,OUT,N,D,ROOT,data


def splits():
    ids={r['task_id'] for r in read(ROOT/'manifests/toolsandbox_inventory_s42.json')['episodes']}
    parts={}
    for split,size in [('train',43),('validation',13),('test',73)]:
        items=read(N/'manifests'/(split+'.json'))['episodes']
        parts[split]={r['task_id'] for r in items}
        assert len(items)==len(parts[split])==size
    assert len(ids)==129 and set.union(*parts.values())==ids
    book=read(N/'selected_handbook.json')['metadata']['learning_stats']
    assert set(book['toolsandbox_fit_ids'])==parts['train']
    assert set(book['toolsandbox_selection_ids'])==parts['validation']
    return parts


def from_lines(folder,name):
    with (folder/(name+'.jsonl')).open(encoding='utf-8-sig') as f:
        return history.index(map(json.loads,f),'task_id')


def audit():
    test=splits()['test']
    history.toolsandbox()  # Re-check historical worker, checkpoint, costs and dispatcher config.
    table=rows(D/'audit-with-baselines.csv')
    records=[]
    for name,method,router in [('single_cap7','Single',''),('jev114','M1','jev'),('gemini','M1','gemini'),
                               ('nemotron','M1','nemotron'),('magentic','Magentic-One',''),('skill-test','SkillOrchestra','')]:
        selected=history.index((r for r in table if r['method']==name and r['task_id'] in test),'task_id',test)
        native=method in ('Magentic-One','SkillOrchestra')
        if native:
            folder=N/next(iter(selected.values()))['source']
            config=read(folder/'experiment_config.json')
            assert sha(ROOT/'configs/toolsandbox/native_systems.yaml')==config['config_sha256']
            if name=='skill-test':
                assert sha(N/'selected_handbook.json')==config['handbook_sha256']
        elif name=='nemotron':
            folder=D.parent/'official-nemotron-35-decision-8b-paid-s42/nemotron'
        else:
            folder=history.Path(read(D/'plan.json')['methods'][name])
        if name!='nemotron':
            public=from_lines(folder,'public_trace')
            private=from_lines(folder,'private_eval')
        bad=0
        for uid,r in selected.items():
            if native or r['source']=='official_original':
                trace,evaluation=public[uid],private[uid]
                path=folder/'public_trace.jsonl'
            else:
                path=(folder if name=='nemotron' else D/name)/'maps_only'/(uid+'.json')
                obj=read(path)
                trace,evaluation=obj['trace'],obj['evaluation']
            assert trace['task_id']==uid==evaluation['task_id']
            metrics=evaluation['metrics']
            for k in ('similarity','milestone_similarity'):
                history.close(metrics[k],r[k])
            assert trace['executor_steps']<=12 and trace['tool_calls']<=16
            oversized=native and any(sum('tool' in o for o in x['observations'])>7 for x in trace['trajectory'])
            bad+=int(oversized)
            usage=trace['usage']
            if native:
                usage={k:sum(trace['usage_by_component'][kind].get(k,0) for kind in ('worker','orchestrator'))
                       for k in ('input_tokens','output_tokens')}
            tok=sum(usage[k] for k in ('input_tokens','output_tokens')) if trace.get('attempt_count',1)==1 else None
            records.append(dict(protocol='toolsandbox',method=method,router=router,uid=uid,
                source=r['source'],group=r['group'],quality=int(r['etp']=='True'),path=str(path.resolve().relative_to(ROOT)),
                sha=episode_hash([trace,evaluation]),raw_usd=float(r['cost_usd']),tokens=tok,
                oversize=oversized,**{k:metrics[k] for k in ('similarity','milestone_similarity','minefield_similarity')}))
        print(name,len(selected),'over cap',bad,flush=True)
    data.save(OUT/'sandbox_evidence.json',records)


def episode_hash(value):
    return data.digest(json.dumps(value,sort_keys=True,ensure_ascii=False).encode())


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    audit()
