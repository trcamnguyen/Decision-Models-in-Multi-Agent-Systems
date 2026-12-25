"""Resume the same ledger. Recover only exact Translate requests after service failure."""
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import patch
import run_apibank_core_deepseek as run


def main():
    original = run.cohort.environment
    prior = run.cohort.prior
    protocol = run.read(run.OUT/'protocol.json')
    assert run.digest(run.Path(run.__file__).read_bytes()) == protocol['runner']
    assert run.read(run.OUT/'meter.json')['pending']==0
    for_existing = {}
    for uid in ('L1-309','L1-310'):
        path=run.base.ROOT/'etp_s42_b30_jev114_restored'/'jev'/(uid+'.json')
        assert run.digest(path.read_bytes())==protocol['reference'][uid]
        for s in run.read(path)['steps']:
            a=s['action']
            if a.get('name')=='Translate' and a.get('output') and not a.get('exception'):
                for_existing[run.json.dumps(a['arguments'],sort_keys=True)]=(uid,a['output'])

    def service(name,args):
        key=run.json.dumps(args,sort_keys=True)
        try:
            value=prior.live(name,args)
            source='live'
        except prior.ServiceError:
            if name!='Translate' or key not in for_existing:
                raise
            value=for_existing[key][1]
            source='cached tool observation matching all arguments'
        if name=='Translate' and key in for_existing:
            uid=for_existing[key][0]
            run.save(run.OUT/'services'/(uid+'.json'),dict(source=source,arguments=args,output=value))
            print(uid,source,flush=True)
        return value

    @contextmanager
    def environment():
        with original(service) as catalog:
            yield catalog

    with patch.object(run.cohort,'environment',environment):
        run.main(SimpleNamespace(run=True,jobs=20))


if __name__=='__main__':
    import sys
    if not __debug__ or sys.argv[1:]!=['--run']:
        raise SystemExit('Requires --run and assertions')
    main()
