"""Read-only diagnostic on locked traces. Uses no inference."""
import csv
import json
from pathlib import Path
from collections import Counter
from hashlib import sha256
from routerlab.apibank.validated import parse, convert

BASE=Path(__file__).resolve().parents[1]
ROOT=BASE/'runs/apibank'


def category(raw,view):
    try:
        name,args=parse(raw)
    except ValueError:
        return 'format'
    if name=='Finish':
        return ('finish' if set(args)=={'answer'} and isinstance(args['answer'],str)
                and args['answer'].strip() else 'format')
    tools={t['name']:t for t in view['tools']}
    if name not in tools:
        return 'unavailable'
    try:
        convert(tools[name]['input_parameters'],args)
    except ValueError:
        return 'arguments'
    return 'candidate'


def analyze():
    with (BASE/'reports/apibank/episodes.csv').open(encoding='utf8') as f:
        rows=[r for r in csv.DictReader(f) if r['mode'] in ('route_only','jev')]
    stats={}
    for r in rows:
        ep,m=r['episode'],r['mode']
        suffix='' if r['origin']=='original' else '_restored'
        path=ROOT/('etp_s42_b30_jev114'+suffix)/m/(ep+'.json')
        assert sha256(path.read_bytes()).hexdigest()==r['trace_sha256']
        t=json.loads(path.read_bytes())
        counts=stats.setdefault(m,Counter())
        found=False
        for s in t['steps']:
            counts['steps']+=1
            ds=s['prediction']['drafts']
            view=t['events'][s['event_range'][0]]['state']['task']
            for j,(a,b) in enumerate(zip(ds,ds[1:])):
                if (a.get('released') and b.get('released') and a['author']==b['author']
                        and a['call']==b['call']):
                    found=True
                    tag=category(b['call'],view)
                    counts['repeat_steps']+=1
                    counts[tag]+=1
                    counts[tag+'_later_drafts']+=len(ds)-2-j
                    counts[tag+'_changed']+=int(s['prediction']['call']!=b['call'])
                    counts[tag+'_executed_error']+=int(bool(s['action'].get('exception')))
                    counts[tag+'_reroute_same']+=int(b.get('next')==b['author'])
                    break
        counts['repeat_tasks']+=found
        counts['tasks']+=1
    assert all(c['tasks']==242 for c in stats.values())
    return stats


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    print(json.dumps(analyze(),indent=2,sort_keys=True))
