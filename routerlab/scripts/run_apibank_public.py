"""Portable entry point for fresh ETP-242 runs, independent of historical ledgers."""
import argparse
from collections import Counter
from pathlib import Path
import time
from unittest.mock import patch

from dotenv import load_dotenv
import apibank_etp242 as cohort
import run_apibank_restored as runner
from routerlab.apibank import episode, etp30, progress
from routerlab.apibank.data import read, save, digest

base = runner.base
pilot = base.pilot
MANIFEST = pilot.BASE / 'manifests'
METHODS = ('single10','single30','fixed','route_only', *progress.METHODS)


def batches():
    # Use the frozen eligibility lists, never any old traces or outcome labels.
    for name in ('eligibility','pilot_inputs','extension_inputs'):
        frozen = MANIFEST/('apibank_'+name+'.json')
        existing = base.OUT/(name+'.json')
        if frozen.exists() or not existing.exists():
            base.freeze(existing, read(frozen))
    return cohort.cohort()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--method', choices=METHODS, required=True)
    parser.add_argument('--episode', help='Restrict to a single episode ID')
    parser.add_argument('--run', action='store_true', help='Request paid inference')
    parser.add_argument('--max-usd', type=float, help='Cumulative per-method spending guard')
    parser.add_argument('--online-tools', action='store_true', help='Allow external Dictionary and Translate')
    args = parser.parse_args()
    if args.run and not (args.max_usd is not None and 0 < args.max_usd < float('inf')):
        parser.error('--run requires a positive finite --max-usd')
    batch = batches()
    if args.episode:
        if args.episode not in batch:
            parser.error('Unknown episode')
        batch = {args.episode: batch[args.episode]}
    manifest = read(cohort.MANIFEST)
    if args.run and not args.online_tools and any(manifest[k]['origin']=='online' for k in batch):
        parser.error('Selected tasks include external tools. Use --online-tools to opt in.')
    mode = 'single' if args.method.startswith('single') else args.method
    limit = 30 if args.method=='single30' else 10
    folder = base.ROOT/'public_242'/args.method
    with cohort.environment() as catalog, patch.object(episode,'ACTION_LIMIT',limit):
        tasks = {ep:episode.public(ps,catalog) for ep,ps in batch.items()}
        if any(not t['tools'] or not t['user'] for t in tasks.values()):
            raise ValueError('Missing public inputs')
        print(args.method,len(tasks),Counter(ep[:2] for ep in tasks),'actions',limit)
        if not args.run:
            return
        load_dotenv(pilot.BASE/'.env')
        policy = (dict(progress_sha256=digest(Path(progress.__file__).read_bytes()))
                  if mode in progress.METHODS[1:] else {})
        base.freeze(folder/'protocol.json',dict(method=args.method,actions=limit,**policy,
                    manifest=digest(cohort.MANIFEST.read_bytes()),expert=pilot.EXPERT,
                    reviewer=pilot.REVIEWER,router=base.MODEL,cap=args.max_usd,floor=pilot.FLOOR))
        if (folder/'meter.json').exists() and read(folder/'meter.json')['inflight']:
            raise RuntimeError('Check unresolved spending before resuming')
        with patch.object(pilot,'OUT',folder), patch.object(pilot,'LIMIT',args.max_usd):
            meter = runner.Meter()
            for ep, task in sorted(tasks.items()):
                path = folder/'traces'/(ep+'.json')
                if path.exists():
                    trace = read(path)
                    if trace['initial'] != task or trace['episode'] != ep or trace['mode'] != mode:
                        raise ValueError(ep)
                    continue
                backend = base.Backend114(meter)
                start = time.monotonic()
                try:
                    controller = progress if mode in progress.METHODS else etp30
                    result = controller.run_episode(task,batch[ep][0].level,backend,mode)
                except Exception:
                    save(folder/'errors'/f'{ep}-{time.time_ns()}.json',backend.events)
                    raise
                save(path,dict(episode=ep,mode=mode,events=backend.events,
                               seconds=time.monotonic()-start,**result))
                print(ep, result['stop'], round(meter.state['cost'],6),flush=True)
            base.freeze(folder/('locked-'+(args.episode or 'all')+'.json'),
                        {ep:digest((folder/'traces'/(ep+'.json')).read_bytes()) for ep in tasks})


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    main()
