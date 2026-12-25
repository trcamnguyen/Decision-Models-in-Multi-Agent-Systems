"""Offline-first LiteMAS v2. No network, environment mutation or credentials at import."""
from pathlib import Path
import hashlib
import json

ROOT = Path(__file__).resolve().parents[3]
SPEC = json.loads((ROOT/'configs/litemas/v2.json').read_bytes())
BASELINES = ('Single','Fixed','Random','Magentic-One','SkillOrchestra')
ARMS = dict(M1='routing', M2='core', M3='progress', M4='structured')


def cells():
    for protocol, n in SPEC['units'].items():
        strict = protocol == 'strict'
        if not strict:
            for method in BASELINES:
                yield protocol, method, '', n
        for m in (('M2','M4') if strict else ARMS):
            for router in SPEC['routers']:
                if m != 'M3' or router in ('jev','nemotron'):
                    yield protocol, m, router, n


def schedule(protocol, ids):
    keys = [(m,r) for p,m,r,_ in cells() if p == protocol]
    if not keys:
        raise ValueError(protocol)
    for i, uid in enumerate(sorted(ids)):
        j = i % len(keys)
        for method, router in keys[j:]+keys[:j]:
            yield uid, method, router


def seed_for(uid, seed=42):
    return int.from_bytes(hashlib.sha256(f'{seed}/{uid}'.encode()).digest()[:8], 'big')
