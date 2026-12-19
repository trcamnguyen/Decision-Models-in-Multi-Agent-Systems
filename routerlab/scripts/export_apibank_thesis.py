"""Export task-level counts from the original private audit archive. No prompts or credentials."""
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
ROOT = BASE / 'runs/apibank'
REPORT = BASE / 'reports/apibank'
CACHE = BASE.parent / 'output'
OLD = CACHE / 'apibank_etp242'
NEW = CACHE / 'apibank_single30_242'


def rows(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def load(path):
    return json.loads(path.read_bytes())


def summarize(ep, mode, path, sha, label, meta, family):
    assert hashlib.sha256(path.read_bytes()).hexdigest() == sha
    t = load(path)
    assert t['episode'] == ep and t['mode'] == ('single' if mode.startswith('single') else mode)
    events, steps = t['events'], t['steps']
    kinds = Counter(e['kind'] for e in events)
    assert not set(kinds) - {'proposer','binder','verifier','review','screen','next_action'}
    drafts = [d for s in steps for d in s['prediction']['drafts']]
    assert len(drafts) == kinds['proposer'] + kinds['binder'] + kinds['verifier']
    assert len(steps) <= (30 if mode == 'single30' else 10)
    def repairs(s):
        ds = s['prediction']['drafts']
        return any(d.get('verdict') == 'REVISE' and i+1 < len(ds) and
                   ds[i+1]['call'] != d['call'] for i,d in enumerate(ds))
    return dict(episode=ep, mode=mode, level=ep[:2], group=meta['group'], origin=meta['origin'],
                family=family, etp=int(label['etp']), stop=t['stop'], actions=len(steps),
                errors=sum(bool(s['action'].get('exception')) for s in steps),
                generations=len(drafts)+kinds['review'], decisions=kinds['screen']+kinds['next_action'],
                **{k:kinds[k] for k in ('proposer','binder','verifier','review','screen','next_action')},
                escalate=sum(d.get('screen')=='ESCALATE' for d in drafts),
                revise=sum(d.get('verdict')=='REVISE' for d in drafts),
                accept=sum(d.get('verdict')=='ACCEPT' for d in drafts),
                actions_rewritten_after_feedback=sum(repairs(s) for s in steps),
                first_stop=sum(s['prediction']['drafts'][0].get('next')=='STOP' for s in steps),
                changed_action=sum(bool(s['prediction']['call']) and s['prediction']['call'] !=
                                   s['prediction']['drafts'][0]['call'] for s in steps),
                usd=round(sum(e['usd'] for e in events),12), trace_sha256=sha, reason=label['reason'])


def main():
    prev = rows(OLD/'etp_audit.csv')
    single = {r['episode']:r for r in rows(NEW/'etp_audit.csv')}
    families = {r['episode']:r['api_set'] for r in rows(OLD/'api_families.csv')}
    locked = load(OLD/'locked.json')
    lock30 = load(NEW/'locked.json')
    data = []
    for r in prev:
        ep, mode = r['episode'], r['mode']
        key = mode+'/'+ep
        folder = 'v1' if r['inherited']=='True' else (
            'b30_jev114' if r['origin']=='original' else 'b30_jev114_restored')
        path = ROOT / ('etp_s42_'+folder) / (key+'.json')
        assert locked[key] == r['trace_sha256']
        data.append(summarize(ep, 'single10' if mode=='single' else mode, path,
                              locked[key], r, r, families[ep]))
        if mode == 'single':
            path = ROOT/'etp_s42_single30_242/single'/(ep+'.json')
            assert lock30[ep] == single[ep]['sha256']
            data.append(summarize(ep,'single30',path,lock30[ep],single[ep],r,families[ep]))
    assert len(data)==len({(r['episode'],r['mode']) for r in data})==1210
    REPORT.mkdir(exist_ok=True,parents=True)
    with (REPORT/'episodes.csv').open('w',encoding='utf-8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(data[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(sorted(data,key=lambda r:(r['episode'],r['mode'])))


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    main()
