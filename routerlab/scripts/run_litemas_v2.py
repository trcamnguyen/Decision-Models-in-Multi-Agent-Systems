"""Build rotated pilot queues or run the fully disconnected smoke test."""
import argparse
from dataclasses import asdict
from unittest.mock import patch
import apibank_dev100 as dev
from routerlab.apibank import episode,data
from routerlab.litemas_v2 import ROOT,SPEC,schedule
from routerlab.litemas_v2.systems import unit
from audit_sandbox_v2 import splits, N
from audit_litemas_v2 import OUT


def pilot():
    tasks,_,_=dev.load()
    book=data.read(ROOT/'reports/apibank_skillorchestra/handbook.json')
    assert set(book['fit']).isdisjoint(book['validation'])
    assert set(book['fit']+book['validation'])==set(tasks)
    for p,ids in [('etp',tasks),('toolsandbox',splits()['validation'])]:
        for uid,m,r in schedule(p,ids):
            if p=='etp' and m=='SkillOrchestra' and uid in book['fit']:
                continue
            yield dict(phase='pilot',run='pilot-v2',benchmark=p,method=m,router=r,seed=42,task=uid,
                       split='train100' if p=='etp' else 'validation13')


def main_queue(full=False):
    matrix=data.read(OUT/'api_evidence.json')
    strict={x['uid'] for x in matrix if x['protocol']=='strict'}
    assert len(strict)==447
    from audit_litemas_v2 import rows
    include={(x['protocol'],x['method'],x['router']) for x in rows(OUT/'matrix.csv')
             if full or x['status']=='run'}
    for p,ids in [('etp',data.read(ROOT/'manifests/apibank_etp_s42_242.json')),
                  ('toolsandbox',splits()['test']),('strict',strict)]:
        for uid,m,r in schedule(p,ids):
            if (p,m,r) in include:
                yield dict(phase='main',run='main-v2',benchmark=p,method=m,router=r,seed=42,
                           task=uid,split='strict447' if p=='strict' else 'test')


def prepare_pilot():
    from routerlab.litemas_v2.systems import native_config,handbook
    from routerlab.toolsandbox.native_cli import _prepare
    scenarios,specs=_prepare(native_config(),N/'manifests/validation.json',None,offline=True)
    return dev.load(),scenarios,{x['task_id']:x for x in specs},handbook()


def pilot_unit(ctx,prepared,send,gates=None):
    if ctx['phase']!='pilot':
        raise ValueError('Pilot only')
    (tasks,banks,fixtures),scenarios,specs,book=prepared
    uid=ctx['task']
    if ctx['benchmark']=='toolsandbox':
        return unit(ctx,specs[uid],send,scenarios=scenarios,book=book,gates=gates)
    if ctx['method']=='SkillOrchestra' and uid not in data.read(
            ROOT/'reports/apibank_skillorchestra/handbook.json')['validation']:
        raise ValueError('Training overlap')
    task=tasks[uid]
    env=dev.Replay(task,banks.get(str(task['level']),{}),fixtures[uid])
    with patch.object(episode,'Environment',return_value=env):
        return unit(ctx,task['initial'],send)


def persist(folder,ctx,run):
    """Write only to a fresh per-attempt directory. No provider headers in the journal."""
    folder.mkdir(parents=True,exist_ok=False)
    try:
        value,ledger,responses=run()
    except Exception as exc:
        if hasattr(exc,'ledger'):
            data.save(folder/'attempt.json',dict(ledger=asdict(exc.ledger),responses=exc.responses,
                      exception=type(exc).__name__))
        raise
    if ledger.context!=ctx:
        raise ValueError('Mismatched attempt identity')
    data.save(folder/'attempt.json',dict(ledger=asdict(ledger),responses=responses))
    if isinstance(value,tuple):
        value,private=value
        data.save(folder/'evaluation.json',private)
    data.save(folder/'trace.json',value)
    data.save(folder/'locked.json',{p.name:data.digest(p.read_bytes()) for p in folder.glob('*.json')})


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--smoke',action='store_true')
    parser.add_argument('--queues',action='store_true')
    args=parser.parse_args()
    if not __debug__:
        raise RuntimeError('Assertions required')
    if args.queues:
        for name,queue in [('pilot',pilot()),('quality',main_queue()),('full',main_queue(True))]:
            items=list(queue)
            assert len(items)==len({(r['benchmark'],r['task'],r['method'],r['router']) for r in items})
            path=ROOT/'runs/litemas_v2'/(name+'.json')
            data.save(path,items)
            print(name,len(items),data.digest(path.read_bytes()))
    if args.smoke:
        import preflight_litemas_v2
        preflight_litemas_v2.main()
    print('Offline. No payments authorized.')


if __name__=='__main__':
    main()
