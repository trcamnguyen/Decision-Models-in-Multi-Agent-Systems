"""Paired GPT-4.1 caller ablation. Reuse native single and frozen Qwen 2B."""
import hashlib, json, os, sys, urllib.request
from pathlib import Path
from datetime import datetime, timezone
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
from multiprocessing import get_context
OUT = Path(__file__).resolve().parents[1] / "runs/telecom/native_single"/"modal-openai-pilot24-qwen35-2b-gpt41-s42"
import run_telecom_backbone_pilots as pilot
from run_telecom_native_single import _json, _write, _refresh, _protocol
stock = pilot.stock
KEY = 'qwen35-2b'

def credit():
    req = urllib.request.Request('https://openrouter.ai/api/v1/credits',
        headers={'Authorization':'Bearer ' + os.environ['OPENROUTER_API_KEY']})
    info = json.load(urllib.request.urlopen(req, timeout=15))['data']
    return info['total_credits'] - info['total_usage']

def play(config,row):
    pilot.select_worker(config,KEY)
    rec = stock.run_one(row)
    if rec['private']['evaluation_available']:
        msgs = rec['private']['native_simulation']['messages']
        users = [m['raw_data'] for m in msgs if m['role']=='user' and m.get('raw_data')]
        agents = [m['raw_data'] for m in msgs if m['role']=='assistant' and m.get('raw_data')]
        rec['public']['models_verified'] = bool(agents and users) and all(
            m['model']==pilot.BACKBONES[KEY][0] for m in agents) and all(
            m['provider']=='OpenAI' and m['model'].removeprefix('openai/') in ('gpt-4.1','gpt-4.1-2025-04-14') for m in users)
    return rec

def main():
    for f in (pilot.ROOT/'.env',pilot.ROOT.parent/'.env'):
        stock.load_dotenv(f,override=False)
    config=pilot.load(pilot.ROOT/'configs/telecom/modal_single.yaml')
    selected=pilot.manifest(config)
    ref=_json(pilot.output(KEY)/'protocol.json')
    assert selected==ref['manifest'] and pilot.settings_for(config,KEY)==ref['settings']
    assert not pilot.credential_errors(config)
    config['user_simulator'].update(checkpoint='openrouter/openai/gpt-4.1',
        extra_body={'provider':{'only':['openai'],'allow_fallbacks':False}})
    stock.OUT=pilot.BASE
    stock.initialize(config,selected)
    settings=pilot.select_worker(config,KEY)
    info=stock.runtime.inspect()
    proto=_protocol(settings,selected,info['runtime'])
    for k in ('code_sha256','native'):
        assert proto[k]==ref[k],k
    proto.update(agent='llm_agent',backbone=KEY,tool_parser=pilot.BACKBONES[KEY][2],
        launcher_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        stock_sha256=hashlib.sha256(Path(stock.__file__).read_bytes()).hexdigest())
    assert proto['stock_sha256']==ref['stock_sha256']
    print('Matched protocol, native tools',len(info['assistant_tools']),info['caller_tool_count'])
    if '--run' not in sys.argv: return
    if (OUT/'protocol.json').exists():
        assert _json(OUT/'protocol.json')==proto
    else: _write(OUT/'protocol.json',proto)
    def path(row):return OUT/'episodes'/row['episode_id']/'result.json'
    pending=[]
    for row in selected['episodes']:
        if path(row).exists():
            r=_json(path(row))
            if r['private']['evaluation_available']:
                assert r['public']['models_verified']
                continue
            assert r['private']['error']['kind']=='infrastructure_error'
        pending.append(row)
    ctx=get_context('spawn')
    jobs={}
    start=left=credit()
    print('Start',datetime.now(timezone.utc),start,len(pending))
    with ProcessPoolExecutor(max_workers=5,mp_context=ctx,initializer=stock.initialize,
                             initargs=(config,selected,ctx.Lock())) as pool:
        while pending or jobs:
            limit=min(5, max(0,int((left-.1)/.33)))
            if len(pending)==24: limit=min(2,limit)
            while pending and len(jobs)<limit:
                row=pending.pop(0)
                jobs[pool.submit(play,config,row)]=row
            if not jobs: break
            for job in wait(jobs,return_when=FIRST_COMPLETED).done:
                row=jobs.pop(job)
                rec=job.result()
                p=path(row)
                if p.exists():p.rename(p.with_name(f'attempt-{p.stat().st_mtime_ns}.json'))
                _write(p,rec)
                pub,r=rec['public'],rec['private']
                print(datetime.now(timezone.utc), row['episode_id'],r['official_reward'],pub['termination_reason'],pub.get('native_user_cost'),pub.get('models_verified'),flush=True)
                if not pub.get('models_verified'):pending.clear()
            try: left=credit()
            except Exception: left=0
            print('Remaining',round(left,5),flush=True)
    summary=_refresh(OUT,selected)
    print('Scored',summary['official_evaluated'],'pass',summary['passed'])
    return int(summary['official_evaluated']!=24)

if __name__=='__main__':sys.exit(main())
