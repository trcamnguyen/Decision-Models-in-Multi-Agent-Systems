"""Fail-closed offline freeze. No approval, pilot or final lock implied."""
import argparse
import hashlib
import json
from importlib.metadata import version

from routerlab.litemas import frozen
from routerlab.litemas_v2 import ROOT,SPEC,cells
from routerlab.apibank import data
from routerlab.toolsandbox import UPSTREAM_REVISION
from routerlab.toolsandbox.official import installed_revision
from audit_sandbox_v2 import splits
from audit_litemas_v2 import OUT, rows, A

LOCK=ROOT/'configs/litemas/v2.offline.lock.json'
ASSETS="""
configs/litemas/v1.lock.json configs/litemas/v2.json configs/litemas/v2.prices.json
configs/toolsandbox/native_systems.yaml configs/toolsandbox/official_single_cap7.yaml
docs/LITEMAS_V2_HANDOFF_VI.md docs/APIBANK_ETP_V1_VI.md
docs/LITEMAS_V2_OFFLINE_VI.md docs/APIBANK_PROGRESS_SR_VI.md reports/litemas_v2/README.md
docs/TOOL_SANDBOX_END_TASK_PASS_RUBRIC_V1_VI.md docs/TOOL_SANDBOX_OFFICIAL_PROTOCOL_VI.md
manifests/apibank_jev_s42.json manifests/apibank_etp_s42_242.json manifests/apibank_etp_s42_209.json
manifests/toolsandbox_inventory_s42.json
reports/apibank_skillorchestra/handbook.json reports/apibank_skillorchestra/single_matched_v1.lock.json
reports/litemas_v1/matrix.csv
scripts/verify_apibank_single_matched.py scripts/fit_apibank_skill.py scripts/run_apibank_skill.py
scripts/verify_legacy_jev_sr.py
scripts/apibank_dev100.py scripts/apibank_etp209.py scripts/apibank_etp242.py
scripts/run_apibank_progress_sr.py scripts/run_apibank_nemotron.py scripts/run_apibank_public.py
scripts/build_experiment_matrix.py scripts/audit_sandbox_v2.py scripts/run_toolsandbox_maps_parser_study.py
scripts/rerun_toolsandbox_official_maps.py scripts/run_toolsandbox_maps_then_parser.py
tests/test_apibank_structured_regeneration.py tests/test_v2_protocol.py
src/routerlab/apibank/action_edit.py src/routerlab/apibank/structured_regeneration.py
src/routerlab/apibank/skillorchestra.py src/routerlab/apibank/skill_grounding.py
src/routerlab/apibank/native.py src/routerlab/toolsandbox/native_bridge.py
src/routerlab/toolsandbox/native_cli.py src/routerlab/toolsandbox/native_skills.py
src/routerlab/toolsandbox/native_magentic.py src/routerlab/toolsandbox/native_gate.py
runs/toolsandbox/native-systems/paired-s42/selected_handbook.json
runs/toolsandbox/native-systems/paired-s42/manifests/train.json
runs/toolsandbox/native-systems/paired-s42/manifests/validation.json
runs/toolsandbox/native-systems/paired-s42/manifests/test.json
runs/litemas_v2/pilot.json runs/litemas_v2/quality.json runs/litemas_v2/full.json
""".split()


def snapshot():
    frozen.verify()
    assert len(frozen.snapshot()['files'])==59 and installed_revision()==UPSTREAM_REVISION
    assert SPEC['approved_usd']==0 and not data.read(ROOT/'configs/litemas/v2.prices.json')['approved_for_live']
    splits()
    matrix=rows(OUT/'matrix.csv')
    assert [(x['protocol'],x['method'],x['router'],int(x['n'])) for x in matrix]==list(cells())
    assert len(matrix)==46
    assert len(rows(OUT/'results.csv'))==46
    assert len(rows(OUT/'paired_inputs.csv'))==2359
    for name,n in [('pilot',2067),('quality',7202),('full',9561)]:
        assert len(data.read(ROOT/'runs/litemas_v2'/(name+'.json')))==n
    assert sum(int(x['quality_missing']) for x in matrix)==7202
    proofs=data.read(OUT/'api_evidence.json')
    assert len(proofs)==2793 and not any(r['replay_error'] for r in proofs)
    strict={x['uid'] for x in proofs if x['protocol']=='strict'}
    assert len(strict)==447
    reference={k:data.read(A/'reference/replay'/(k+'.json'))['score']['correct'] for k in sorted(strict)}
    assert sum(not x for x in reference.values())==59
    assert len(data.read(OUT/'sandbox_evidence.json'))==438
    assert len(data.read(OUT/'reprice.json'))==2067
    paths={ROOT/p for p in ASSETS}
    for pattern in ('scripts/*litemas_v2.py','src/routerlab/litemas_v2/*.py','validation/apibank_train100/*.json*',
                    'reports/litemas_v2/*.csv','reports/litemas_v2/*.json'):
        paths.update(ROOT.glob(pattern))
    hashes={p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes().replace(b'\r\n',b'\n')).hexdigest()
            for p in sorted(paths)}
    return dict(version='v2-offline-rc1',algorithm='sha256-lf',files=hashes,api_bank=data.REV,
                toolsandbox=UPSTREAM_REVISION,autogen=version('autogen-agentchat'),
                source=SPEC['source'],reference_rejected=[k for k,v in reference.items() if not v],
                pending=['funding approval','live identity, tier and price verification',
                         'six-worker pilot','final budget and production freeze'])


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--create-offline',action='store_true')
    args=p.parse_args()
    if not __debug__:
        raise RuntimeError('Enable assertions')
    current=snapshot()
    if args.create_offline:
        with LOCK.open('x',encoding='utf8') as f:
            json.dump(current,f,indent=2)
            f.write('\n')
    previous=data.read(LOCK)
    if previous!=current:
        missing={k for k in previous['files'].keys() | current['files'].keys()
                 if previous['files'].get(k)!=current['files'].get(k)}
        raise ValueError('Offline snapshot mismatch '+str(sorted(missing)))
    print('V1 59 unchanged. V2 offline verified',len(current['files']),'files. NOT approved for paid collection.')


if __name__=='__main__':
    main()
