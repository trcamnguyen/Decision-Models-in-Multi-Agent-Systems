"""Reprice eligible API traces only from joined raw response journals."""
import argparse
import json
from pathlib import Path
from collections import Counter
from audit_litemas_v2 import OUT,ROOT,read,sha,data
from routerlab.litemas_v2.metrics import total,charge,prices


def reconcile(archive):
    tariff=prices()
    result={}
    gaps=Counter()
    for row in read(OUT/'api_evidence.json'):
        if row['replay_error'] or row['protocol']=='etp' and row['method'] in ('M1','M2','Fixed'):
            continue
        path=Path(row['path'])
        from_archive=path.parts[0]=='archive'
        path=archive/Path(*path.parts[1:]) if from_archive else ROOT/path
        assert sha(path)==row['sha']
        trace=read(path)
        arm=path.parent
        folder=arm.parent.parent/'journals'/arm.name
        journal=folder/path.stem/(trace['attempt']+'.jsonl') if from_archive else folder/(path.stem+'.jsonl')
        raw=[json.loads(line)['response'] for line in journal.read_bytes().splitlines()]
        assert len(raw)==len(trace['events'])
        costs=[]
        for e,r in zip(trace['events'],raw):
            assert r['id']==e['request_id'] and r['model']==e['model'] and e['provider']==r['provider']
            record=dict(actual=r['model'],provider=r['provider'],tier=r.get('service_tier') or 'default',usage=r['usage'])
            tokens,usd=charge(record,tariff)
            assert tokens==e['input']+e['output']
            costs.append(usd)
            if usd is None:
                gaps[record['provider']]+=1
        result[row['sha']]=dict(journal_sha=sha(journal),usd=total(costs))
    print('Joined',len(result),'missing tariffs',gaps)
    data.save(OUT/'reprice.json',result)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--archive',type=Path,required=True)
    if not __debug__:
        raise RuntimeError('Assertions required')
    reconcile(parser.parse_args().archive.resolve())
