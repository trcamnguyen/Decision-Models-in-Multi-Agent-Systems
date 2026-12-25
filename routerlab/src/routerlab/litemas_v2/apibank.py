"""One isolated process per worker. Never patch a shared threaded runner."""
from unittest.mock import patch
import asyncio
import json
from . import SPEC, ARMS
from .decisions import Adapter, RandomPolicy
from ..apibank import (episode, backend, workflow, etp30, skill_grounding, skillorchestra as so,
                      structured_regeneration as sr)


class Client(episode.EpisodeBackend):
    request = backend.Backend.request

    def __init__(self, router, strict, transport):
        self.guard = lambda: None
        self.events = []
        c = workflow if strict else episode
        self.adapters = {k.name: Adapter(router,k,transport) for k in (c.ROUTE,c.SCREEN)}


def dispatch(task, uid, method, router, transport, *, strict=False, seed=42):
    """Strict never creates an execution environment. Score only after return."""
    if strict and method not in ('M2','M4'):
        raise ValueError('Not in the Strict matrix')
    if method in ARMS and (router not in SPEC['routers'] or method=='M3' and router not in ('jev','nemotron')):
        raise ValueError('Not in the v2 matrix')
    if method not in ARMS and router:
        raise ValueError('Baselines have independent policies')
    if method in ('Single','Magentic-One','SkillOrchestra'):
        return baseline(task,int(uid[1]),method,Independent(transport))
    client = Client(router,strict,transport)
    # Backend.generate uses the module-level function. Never share this context across threads.
    with patch.object(backend,'post_json',transport):
        if strict:
            result = dict(prediction=sr.predict(task,client,ARMS[method]))
        elif method in ('M1','Fixed','Random'):
            if method=='Random':
                client.decide=RandomPolicy(uid,seed).decide
            result = etp30.run_episode(task,int(uid[1]),client,'fixed' if method=='Fixed' else 'route_only')
        else:
            result = sr.run_episode(task,int(uid[1]),client,ARMS[method])
    return dict(result,events=client.events)


class Independent:
    def __init__(self,transport):
        self.events, self.transport = [],transport

    def request(self,kind,url,payload):
        response=self.transport(url,payload,backend.headers(),90)
        self.events.append(dict(kind=kind,payload=payload,response=response))
        return response


def baseline(task,level,method,client):
    if method=='Single':
        with patch.object(episode,'ACTION_LIMIT',30):
            return skill_grounding.single(episode.Environment(level,task),task,None,None,client)
    env=episode.Environment(level,task)
    if method=='SkillOrchestra':
        from run_apibank_skill import handbook
        return so.run(env,task,'gemini',handbook()['prompt'],client)
    if method!='Magentic-One':
        raise ValueError(method)
    team=Team(env,task,client)
    return asyncio.run(team.run())


class Team:
    """AutoGen's native ledger and participants. Each delegation executes one API-Bank action."""
    def __init__(self,env,initial,client):
        self.env,self.initial,self.client=env,initial,client
        self.coordination,self.steps=[],[]
        self.stop=None

    def model(self,kind,messages,response_format=None):
        payload=dict(model=SPEC['orchestrator'],temperature=0,max_tokens=2048,messages=messages)
        if response_format:
            payload['response_format']=response_format
        r=so.call(self.client,kind,so.CHAT,payload)
        u=r.get('usage') or {}
        return dict(text=so.content(r),finish_reason=r['choices'][0]['finish_reason'],
                    usage=dict(input_tokens=u.get('prompt_tokens',0),output_tokens=u.get('completion_tokens',0)))

    def dispatch(self,role,instruction,context):
        from ..toolsandbox.native_bridge import EpisodeLimit
        if self.stop or len(self.steps)>=10:
            raise EpisodeLimit(self.stop or 'limit')
        state=dict(task=self.env.view(),drafts=[],instruction=instruction)
        prompt=episode.RULES+' '+episode.ROLES[role]+episode.FORMAT
        text=so.content(so.call(self.client,role,so.CHAT,so.chat(backend.EXPERT,prompt,state)))
        action=self.env.act(text)
        self.steps.append(dict(prediction=dict(call=text,drafts=[dict(author=role,call=text)]),action=action))
        if self.env.answer is not None:
            self.stop='delivered'
        elif len(self.steps)==10:
            self.stop='limit'
        elif len(self.steps)>=3 and all(s['prediction']['call']==text for s in self.steps[-3:]):
            self.stop='repeat'
        return json.dumps(self.env.view(),ensure_ascii=False)

    async def run(self):
        from autogen_agentchat.teams import MagenticOneGroupChat
        from autogen_agentchat.conditions import FunctionalTermination
        from ..toolsandbox.native_magentic import LedgerClient, ToolSandboxParticipant
        from ..toolsandbox.native_bridge import EpisodeLimit
        members=[ToolSandboxParticipant(self,k,v) for k,v in episode.ROLES.items()]
        group=MagenticOneGroupChat(members,LedgerClient(self),max_turns=9,
                                   termination_condition=FunctionalTermination(lambda messages:bool(self.stop)))
        task=episode.RULES+' Delegate Finish to a worker. '+json.dumps(self.initial,ensure_ascii=False)
        try:
            finished=await group.run(task=task)
            if (not self.stop and finished.messages and not (finished.stop_reason or '').startswith('Max rounds')
                    and finished.messages[-1].source not in {*episode.ROLES,'user'}):
                # Native final response is delivered as text. It cannot create tool effects.
                self.env.answer=finished.messages[-1].content
                self.stop='ledger_final'
        except EpisodeLimit as exc:
            self.stop=str(exc)
        return dict(initial=self.initial,steps=self.steps,answer=self.env.answer,
                    stop=self.stop or 'policy_stop',events=self.client.events,coordination=self.coordination)
