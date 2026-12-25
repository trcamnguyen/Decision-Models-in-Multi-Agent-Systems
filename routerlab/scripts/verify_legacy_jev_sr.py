"""Isolate the old paper module names from the packaged SR runner. Read-only."""
import argparse
import importlib
import sys
from pathlib import Path

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--archive',type=Path,required=True)
    archive=p.parse_args().archive.resolve()
    import routerlab.apibank
    import run_apibank_nemotron
    import apibank_etp242
    routerlab.apibank.__path__.insert(0,str(archive/'src/routerlab/apibank'))
    sys.path.insert(0,str(archive/'scripts'))
    try:
        import run_apibank_independent242
    finally:
        sys.path.pop(0)
        routerlab.apibank.__path__.pop(0)
    import run_apibank_jev_sr242 as legacy
    assert legacy.protocol()==legacy.read(legacy.OUT/'protocol.json')
    frozen=legacy.read(legacy.OUT/'audit/locked.json')
    assert frozen==legacy.read(legacy.OUT/'audit/replay.json') and len(frozen)==484
    for key,h in frozen.items():
        assert legacy.digest((legacy.OUT/'traces'/(key+'.json')).read_bytes())==h
    print('Legacy Jev-SR 484 originals verified')


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Enable assertions')
    main()
