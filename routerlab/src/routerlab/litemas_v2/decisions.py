"""One router per configuration. Caller supplies a metered transport or offline fixture."""
from dataclasses import asdict
import json
import random
import time

from . import SPEC, seed_for
from ..decision_models import (AdapterDecision, _answer_from_systemone, _systemone_question,
                               _usage)
from ..apibank.backend import headers


def identity(router, url, requested, actual):
    model, endpoint, _, _, resolved = SPEC['routers'][router]
    if url != endpoint or requested != model or actual not in (model, resolved):
        raise ValueError(f'Unexpected endpoint/checkpoint for {router}: {actual}')


class Adapter:
    def __init__(self, router, contract, transport, *, cap=256):
        self.router, self.contract, self.transport = router, contract, transport
        self.cap = cap

    def decide(self, state, deadline=None):
        model, url, _, timeout, _ = SPEC['routers'][self.router]
        if deadline is not None:
            timeout = min(timeout, 45, deadline-time.monotonic())
            if timeout <= 0:
                raise TimeoutError('Decision deadline')
        c = self.contract
        legal = dict(c.options)
        if self.router == 'deepseek':
            # Same public evidence and same ordered choices as the typed interface.
            schema = dict(type='object', properties={'action':dict(type='string',enum=list(legal))},
                          required=['action'],additionalProperties=False)
            body = dict(model=model,temperature=0,reasoning={'enabled':False},max_tokens=self.cap,
                        messages=[dict(role='system',content=c.instructions),
                                  dict(role='user',content=json.dumps(dict(state=state,criteria=legal),ensure_ascii=False))],
                        response_format=dict(type='json_schema',json_schema=dict(name=c.name,strict=True,schema=schema)))
        else:
            body = dict(model=model,state=state,questions=_systemone_question(c))
        if deadline is not None:
            raw = self.transport(url,body,headers(),timeout,role=c.name,deadline=deadline)
        else:
            raw = self.transport(url,body,headers(),timeout)
        identity(self.router,url,body['model'],raw.get('model'))
        if self.router == 'deepseek':
            choice = raw['choices'][0]
            obj = json.loads(choice['message']['content'])
            if choice['finish_reason']!='stop' or not isinstance(obj,dict) or set(obj)!={'action'}:
                raise ValueError('Malformed router decision')
            result = AdapterDecision(obj['action'],None,None,_usage(raw.get('usage')),raw,
                                     {'resolved_model':raw['model']})
        else:
            result = _answer_from_systemone(raw,c)
        if not isinstance(result.choice,str) or result.choice not in legal or any(
                result.metadata.get(k) for k in ('refusal','input_truncated','state_tokens_dropped')):
            raise ValueError('Invalid router output')
        return result


class RandomPolicy:
    def __init__(self, uid, seed=42):
        self.rng = random.Random(seed_for(uid,seed))

    def decide(self, contract, state):
        if contract.name != 'next_action':
            raise ValueError('Random never screens')
        return self.rng.choice(list(dict(contract.options)))

    def select(self, payload, state, deadline):
        from ..toolsandbox.contracts import ACTIONS
        return dict(action=self.rng.choice(tuple(ACTIONS)),valid=True,usage={},request={})


def sandbox_adapters(config, router, transport):
    from ..toolsandbox.policies import _routing_contract
    from ..litemas.toolsandbox import SCREEN
    contract, cards = _routing_contract(config)
    route = Adapter(router,contract,transport)
    screening = Adapter(router,SCREEN,transport)

    class Route:
        def select(self, payload, state, deadline):
            request = dict(payload,agent_profiles=cards)
            result = route.decide(request,deadline)
            return dict(action=result.choice,valid=True,usage=asdict(result.usage),raw=result.raw,
                        metadata=result.metadata,request=dict(state=request,contract=asdict(contract)))

    def screen(request,deadline):
        result = screening.decide(request,deadline)
        return result.choice,asdict(result.usage)
    return Route(),screen
