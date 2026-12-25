"""Meter actual sends, never workflow layers. No network implementation or credentials stored."""
import time
from types import SimpleNamespace
from . import SPEC
from .decisions import identity
from ..apibank import backend,action_edit
from ..database.clients import ChatClient

CHAT=SPEC['routers']['deepseek'][1]


class Temporary(RuntimeError):
    """Only a sender may mark an infrastructure failure retryable."""


class Wire:
    def __init__(self,ledger,send):
        self.ledger,self.send=ledger,send
        self.logical=0
        self.responses=[]

    def __call__(self,url,body,headers,timeout,*,role=None,deadline=None):
        model=body['model']
        router=self.ledger.context.get('router')
        if 'questions' in body:
            stage,=body['questions']
            role=stage
        if not role:
            raise ValueError('Missing logical role')
        decision=role in ('screen','next_action','next_toolsandbox_action')
        if decision:
            if not router or SPEC['routers'][router][:2]!=[model,url]:
                raise ValueError('Unexpected decision endpoint')
        elif url!=CHAT or model!=SPEC['orchestrator' if role=='orchestrator' else
                                       'reviewer' if role=='review' else 'expert']:
            raise ValueError('Unexpected chat endpoint')
        body=dict(body)
        if self.ledger.context['benchmark']!='toolsandbox':
            if model==backend.EXPERT:
                body.update(provider=dict(only=['primeintellect/flex'],allow_fallbacks=False,
                                         max_price=dict(prompt=.05,completion=.07)),service_tier='flex')
                if action_edit.COMMON in body['messages'][0]['content']:
                    body['response_format']={'type':'json_object'}
            if model==backend.REVIEWER:
                body.update(provider=dict(sort='price',max_price=dict(prompt=.06,completion=.40)))
            if not decision and self.ledger.context.get('method') in ('M1','M2','M3','M4'):
                timeout=max(timeout,180)
        self.logical+=1
        for attempt in range(1,2+SPEC['retry']['retries']):
            start=time.monotonic()
            duration=timeout if deadline is None else min(timeout,deadline-start)
            if duration<=0:
                self.ledger.failed=True
                raise TimeoutError('Deadline exceeded')
            row=dict(logical=self.logical,attempt=attempt,start=start,role=role,requested=model,
                     tier=body.get('service_tier','default'),used=False,error=None)
            self.ledger.attempts.append(row)
            try:
                response=self.send(url,body,headers,duration)
            except Exception as exc:
                row.update(end=time.monotonic(),error=type(exc).__name__,billed=getattr(exc,'billed',None))
                if not isinstance(exc,(Temporary,TimeoutError,ConnectionError)) or attempt>SPEC['retry']['retries']:
                    self.ledger.failed=True
                    raise RuntimeError('Infrastructure failure') from exc
                wait=time.monotonic()
                backoff=SPEC['retry']['backoff_s']
                time.sleep(backoff if deadline is None else min(backoff,max(0.,deadline-wait)))
                self.ledger.waits.append((wait,time.monotonic()))
                continue
            usage=response.get('usage') or {}
            row.update(end=time.monotonic(),actual=response.get('model'),provider=response.get('provider'),
                       tier=response.get('service_tier') or row['tier'],
                       usage=usage,billed=usage.get('cost',usage.get('cost_usd')),request_id=response.get('id'))
            self.responses.append(response)
            try:
                if decision:
                    identity(router,url,model,row['actual'])
                elif row['actual']!=model:
                    raise ValueError('Checkpoint drift')
                if self.ledger.context['benchmark']!='toolsandbox' and model==backend.EXPERT and (
                        row['provider']!='PrimeIntellect' or response.get('service_tier','flex')!='flex'):
                    raise ValueError('Expert provider drift')
            except ValueError:
                self.ledger.failed=True
                row['error']='identity'
                raise
            row['used']=True
            return response

    def api(self,url,body,headers,timeout):
        if 'questions' in body:
            role=next(iter(body['questions']))
        elif body.get('response_format',{}).get('json_schema',{}).get('name') in ('next_action','screen'):
            role=body['response_format']['json_schema']['name']
        else:
            role={backend.REVIEWER:'review',SPEC['orchestrator']:'orchestrator'}.get(body['model'],'expert')
        return self(url,body,headers,timeout,role=role)


class SandboxChat(ChatClient):
    """Reuse native message construction and parsing. Disable the outer retry loop."""
    def __init__(self,settings,role,wire):
        self.settings=settings
        self.request_settings={'max_transient_retries':0}
        self.role,self.wire=role,wire
        self.client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=self.create)))

    def call(self,*args,**kwargs):
        self.deadline=kwargs['deadline']
        return super().call(*args,**kwargs)

    def create(self,timeout,**body):
        from openai.types.chat import ChatCompletion
        body.update(body.pop('extra_body',{}))
        raw=self.wire(CHAT,body,backend.headers(),timeout,role=self.role,deadline=self.deadline)
        return ChatCompletion.model_validate(raw)
