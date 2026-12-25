"""Isolated API-Bank controls. The frozen offline candidate and the 15-cell series stay read-only."""
from __future__ import annotations

import asyncio
import json
import math
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from importlib.metadata import version

import apibank_dev100 as dev
from routerlab.apibank import backend, data, episode, skillorchestra as so
from routerlab.litemas_v2 import ROOT
from routerlab.litemas_v2.apibank import Team
from routerlab.litemas_v2.metrics import Ledger, prices
from routerlab.litemas_v2.transport import Wire, Temporary
from routerlab.toolsandbox.native_bridge import EpisodeLimit

BASE = ROOT/'runs/apibank'
OUT = BASE/'controls_ds_v1'
MODEL = 'deepseek/deepseek-v4.1-flash-1214'
WORKER = 'qwen/qwen3.5-9b'
MAG = 'Magentic-One'
SKILL = 'SkillOrchestra'
SEED = 42
CONFIG = dict(worker=WORKER, controller=MODEL, actions=10, worker_tokens=512,
              magentic_tokens=2048, skill_tokens=1024, seed=SEED, auto_gen='0.7.5')


def check():
    if (backend.REVIEWER, backend.EXPERT, episode.ACTION_LIMIT, version('autogen-agentchat')) != (
            MODEL, WORKER, 10, CONFIG['auto_gen']):
        raise ValueError('Model, budget or AutoGen version changed')
    lock = data.read(ROOT/'configs/litemas/v2.offline.lock.json')
    for name, sha in lock['files'].items():
        if data.digest((ROOT/name).read_bytes().replace(b'\r\n', b'\n')) != sha:
            raise ValueError('Frozen source changed: '+name)


def make_context(method, uid, phase='main', variant='default'):
    if method not in (MAG, SKILL) or (phase=='main' and not uid.startswith('L')) or (
            phase!='main' and not uid.startswith('T')):
        raise ValueError('Wrong arm or split')
    return dict(benchmark='etp', method=method, task=uid, router='', orchestrator=MODEL,
                run=OUT.name, seed=SEED, phase=phase, variant=variant,
                split='test' if phase=='main' else 'train100')


class Client:
    def __init__(self, ctx, send):
        self.ledger = Ledger(ctx)
        self.wire = Wire(self.ledger, send)
        self.events = []

    def request(self, kind, url, payload):
        worker = kind in episode.ROLES
        if kind not in (*episode.ROLES, 'orchestrator', 'learner') or url != so.CHAT or (
                payload['model'] != (WORKER if worker else MODEL)):
            raise ValueError('Unexpected control endpoint')
        start = len(self.ledger.attempts)
        # The frozen wire's DeepSeek branch is named "review". Reuse only its
        # transport policy, including price ceilings, and record the real role.
        try:
            response = self.wire(url, payload, {}, 180, role='expert' if worker else 'review')
        finally:
            for row in self.ledger.attempts[start:]:
                row.update(role='expert' if worker else kind, actor=kind)
        self.events.append(dict(kind=kind, payload=payload, response=response))
        return response

    def chat(self, kind, payload):
        return so.content(so.call(self, kind, so.CHAT, payload))


class Magentic(Team):
    """Inherit the native AutoGen team, two ledgers, replan and final synthesis."""
    def model(self, kind, messages, response_format=None):
        req = dict(model=MODEL, temperature=0, max_tokens=2048, messages=messages,
                   reasoning={'enabled':False})
        if response_format:
            req['response_format'] = response_format
        resp = so.call(self.client, kind, so.CHAT, req)
        u = resp['usage']
        return dict(text=so.content(resp), finish_reason='stop',
                    usage=dict(input_tokens=u['prompt_tokens'], output_tokens=u['completion_tokens']))

    def dispatch(self, role, instruction, context):
        if self.stop or len(self.steps) >= episode.ACTION_LIMIT:
            raise EpisodeLimit(self.stop or 'limit')
        # The worker sees executed evidence, never a fictitious unexecuted draft.
        state = dict(task=self.env.view(), drafts=[], instruction=instruction)
        if role=='verifier' and self.steps:
            state['last_executed'] = self.steps[-1]['prediction']['call']
        prompt = episode.RULES+' '+episode.ROLES[role]+episode.FORMAT
        text = self.client.chat(role, so.chat(WORKER, prompt, state))
        # The ETP Translate service owns an asyncio.run. AutoGen already has
        # a running event loop on this thread. Serialize calls on another thread.
        with ThreadPoolExecutor(max_workers=1) as tools:
            action = tools.submit(self.env.act, text).result()
        draft = dict(author=role, call=text)
        self.steps.append(dict(prediction=dict(call=text, drafts=[draft]), action=action,
                               instruction=instruction))
        if self.env.answer is not None:
            self.stop='delivered'
        elif len(self.steps)>=episode.ACTION_LIMIT:
            self.stop='limit'
        return json.dumps(self.env.view(), ensure_ascii=False)


def run_mag(env, initial, client):
    return asyncio.run(Magentic(env, initial, client).run())


def execute(ctx, env, initial, send, policy=run_mag, **kwargs):
    c = Client(ctx, send)
    try:
        trace = policy(env, initial, c, **kwargs)
        c.ledger.finish()
        if c.ledger.failed:
            raise RuntimeError('Incomplete infrastructure response')
        trace['events'] = c.events
        return trace, c.ledger, c.wire.responses
    except Exception as e:
        c.ledger.failed = True
        c.ledger.finish()
        e.record = dict(ledger=asdict(c.ledger), responses=c.wire.responses,
                        events=c.events, error=type(e).__name__)
        raise


def billed(ledger):
    return math.fsum(float(a['billed']) for a in ledger.attempts if a['used'])


def development(uid, prepared):
    tasks, banks, fixtures = prepared
    task = tasks[uid]
    return dev.Replay(task, banks.get(str(task['level']), {}), fixtures[uid]), task['initial']


def locked(directory):
    hashes = data.read(directory/'locked.json')
    if set(hashes)!={'trace.json','attempt.json','metrics.json'}:
        raise ValueError('Incomplete control lock')
    for name, expected in hashes.items():
        if data.digest((directory/name).read_bytes()) != expected:
            raise ValueError('Changed control trace')
    return data.read(directory/'trace.json'), Ledger(**data.read(directory/'attempt.json')['ledger'])


def collect(directory, ctx, env, initial, send, policy=run_mag, **kwargs):
    if (directory/'locked.json').exists():
        trace, ledger = locked(directory)
        if ledger.context!=ctx or trace['initial']!=initial:
            raise ValueError('Different task or policy')
        return trace, ledger
    directory.mkdir(parents=True, exist_ok=False)
    try:
        trace, ledger, responses = execute(ctx, env, initial, send, policy, **kwargs)
    except Exception as exc:
        if hasattr(exc, 'record'):
            data.save(directory/'attempt.json', exc.record)
        raise
    data.save(directory/'attempt.json', dict(ledger=asdict(ledger), responses=responses))
    data.save(directory/'trace.json', trace)
    data.save(directory/'metrics.json', dict(**ledger.metrics(prices()), observed_usd=billed(ledger)))
    data.save(directory/'locked.json', {p.name:data.digest(p.read_bytes()) for p in directory.glob('*.json')})
    return trace, ledger


def test_set(method, send, policy=run_mag, **kwargs):
    import apibank_etp242 as cohort
    batch=cohort.cohort()
    if len(batch)!=242:
        raise ValueError('Wrong cohort')
    with cohort.environment() as catalog:
        for uid, points in sorted(batch.items()):
            task=episode.public(points, catalog)
            with episode.LOCK:
                env=episode.Environment(int(uid[1]), task)
            collect(OUT/'test'/method/uid, make_context(method, uid), env, task, send, policy, **kwargs)
            print(method, uid, flush=True)


def sender(limit):
    """One serial process, dedicated cumulative meter. No credentials on offline paths."""
    from dotenv import load_dotenv
    import requests
    import collect_bank_series as series
    if not math.isfinite(limit) or limit<=0:
        raise ValueError('Explicit cumulative USD cap required')
    load_dotenv(ROOT/'.env')
    series.core.OUT, series.core.CAP, series.core.FLOOR, series.core.RESERVE = OUT, limit, .16, .01
    series.LIMIT = limit
    meter = series.Budget()
    meter.data['since_check'] = 0.
    session = requests.Session()

    def send(url, body, headers, timeout):
        if url != so.CHAT or body['model'] not in (MODEL, WORKER):
            raise ValueError('No alternate endpoint')
        # Conservative per-request bound for uncached text and completion.
        max_tokens=body['max_tokens']
        if (len(json.dumps(body, ensure_ascii=False).encode())+1024)*.06/1e6+max_tokens*.4/1e6>.01:
            raise ValueError('Request too large for reservation')
        status, result, cost = series.request(session, meter, url, body, timeout)
        if status=='ok':
            return result
        exc = (Temporary if status=='retry' else RuntimeError)(result)
        exc.billed = cost
        raise exc
    return send
