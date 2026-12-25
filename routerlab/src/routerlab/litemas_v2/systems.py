"""Runtime assembly in an isolated, pre-warmed process. No default network sender."""
from unittest.mock import patch
from contextlib import nullcontext

from . import SPEC, ROOT, BASELINES, ARMS
from . import toolsandbox as ts
from .apibank import dispatch
from .decisions import RandomPolicy, sandbox_adapters
from .metrics import Ledger
from .transport import Wire, SandboxChat
from ..litemas.toolsandbox import official_config
from ..toolsandbox import workflow, native_bridge as bridge
from ..toolsandbox.policies import BaselinePolicy
from ..toolsandbox.config import load_config


class CappedEpisode(bridge.NativeEpisode):
    def _request(self,invoke):
        # The measured transport owns retries. Never extend the real deadline.
        return invoke()

    def dispatch(self,*args,**kwargs):
        self.base_calls=len(self.events)
        return super().dispatch(*args,**kwargs)

    def model(self,kind,messages,**options):
        if kind=='worker' and len(self.events)-self.base_calls>=7:
            options['tools']=None
        return super().model(kind,messages,**options)

    def _execute(self,role,call):
        if len(self.events)-self.base_calls>=7:
            return {'error':'dispatch_tool_budget'}
        return super()._execute(role,call)


def native_config():
    return bridge.read_config(ROOT/'configs/toolsandbox/native_systems.yaml')


def handbook():
    from ..toolsandbox import native_cli, native_skills
    native_skills.load_upstream(native_config())
    return native_cli._load_handbook(ROOT/'runs/toolsandbox/native-systems/paired-s42/selected_handbook.json')


def standalone(method,uid,scenarios,wire,book):
    from ..toolsandbox import native_magentic, native_skills
    config=native_config()
    clients={k:SandboxChat(v,k,wire) for k,v in config['models'].items()}
    ep=CappedEpisode(uid,scenarios,config,clients)
    try:
        if method=='SkillOrchestra':
            if not book:
                raise ValueError('Missing locked handbook')
            fit=book.learning_stats
            if uid in fit['toolsandbox_fit_ids']:
                raise ValueError('Training overlap')
            termination=native_skills.run(ep,book)
        else:
            termination=native_magentic.run(ep)
    except bridge.EpisodeLimit as exc:
        termination=str(exc)
    wire.ledger.finish()
    return ep.result(method,termination)


def sandbox(spec,scenarios,method,router,wire,seed,book):
    uid=spec['task_id']
    if method in ('SkillOrchestra','Magentic-One'):
        return standalone(method,uid,scenarios,wire,book)
    if method=='Single':
        cfg=load_config(ROOT/'configs/toolsandbox/official_single_cap7.yaml')
    else:
        model,url,limit,_,_=SPEC['routers'][router or 'jev']
        cfg=official_config(dict(name='jev',provider='openrouter',checkpoint=model,base_url=url,
                                 context_limit=limit,timeout_seconds=45),
                            kind='model' if router=='deepseek' else 'decision_model')
    clients={k:SandboxChat(v,'simulator' if k==cfg['user_simulator_model'] else 'expert',wire)
             for k,v in cfg['models'].items()}
    class TimedEnvironment(workflow.OfficialEnvironment):
        def evaluate(self):
            wire.ledger.finish()
            return super().evaluate()
    with patch.object(workflow,'OfficialEnvironment',TimedEnvironment):
        if method in BASELINES:
            policy=RandomPolicy(uid,seed) if method=='Random' else BaselinePolicy('fixed')
            return workflow.run_episode(spec,scenarios,cfg,clients,policy)
        review=SandboxChat(dict(checkpoint=SPEC['reviewer'],temperature=0,
                               extra_body=dict(reasoning={'enabled':False})),'review',wire)
        mode={'M1':'routing_only','M2':'litemas','M3':'litemas_progress','M4':'litemas_progress'}[method]
        return ts.run_episode(spec,scenarios,cfg,clients,mode,reviewer=review,
                              adapters=sandbox_adapters(cfg,router,wire),structured=method=='M4')


def unit(context,task,send,*,scenarios=None,book=None,gates=None):
    """Caller persists the private ledger even if the trajectory is rejected."""
    from . import cells
    if not {'run','benchmark','split','task','seed','method','router','phase'}<=context.keys():
        raise ValueError('Incomplete run identity')
    p,m,r,u,s=(context[k] for k in ('benchmark','method','router','task','seed'))
    if (p,m,r) not in {c[:3] for c in cells()} or s not in (SPEC['random_seeds'] if m=='Random' else [42]):
        raise ValueError('Unknown configuration')
    if p=='toolsandbox' and task['task_id']!=u:
        raise ValueError('Wrong scenario')
    ledger=Ledger(context)
    wire=Wire(ledger,send)
    try:
        if p=='toolsandbox':
            from .maps import data3
            if gates is None and context['phase']!='offline':
                raise ValueError('Supply shared Data3 gates')
            with data3(ledger,gates) if gates is not None else nullcontext():
                result=sandbox(task,scenarios,m,r,wire,s,book)
        else:
            result=dispatch(task,u,m,r,wire.api,strict=p=='strict',seed=s)
        ledger.finish()
        if ledger.failed:
            raise RuntimeError('Unresolved infrastructure failure')
        return result,ledger,wire.responses
    except Exception as e:
        ledger.finish()
        e.ledger=ledger
        e.responses=wire.responses
        raise
