"""Exercise every configuration against offline replies. No scoring these fixtures as results."""
import json
import socket
from unittest.mock import patch
from routerlab.litemas_v2 import cells,ROOT,SPEC
from routerlab.litemas_v2.systems import unit, handbook, native_config
from routerlab.apibank import episode, data
from routerlab.apibank.native import native
from routerlab.toolsandbox.native_cli import _prepare
from audit_sandbox_v2 import splits, N
from types import SimpleNamespace
from threading import Lock


class Fixture:
    def __init__(self,context):
        self.ctx=context
        self.count=self.routes=self.progress=self.reviews=0

    def __call__(self,url,body,headers,timeout):
        self.count+=1
        sandbox=self.ctx['benchmark']=='toolsandbox'
        strict=self.ctx['benchmark']=='strict'
        model=body['model']
        obj=dict(model=model,provider='PrimeIntellect',id='fixture-'+str(self.count),
                 usage=dict(prompt_tokens=10,completion_tokens=2,total_tokens=12,cost=0),
                 created=0,object='chat.completion')
        calls=[]
        schema=body.get('response_format',{}).get('json_schema',{}).get('name')
        if 'questions' in body or schema in ('next_action','next_toolsandbox_action','screen'):
            typed='questions' in body
            kind=next(iter(body['questions'])) if typed else schema
            state=body['state'] if typed else json.loads(body['messages'][1]['content'])['state']
            assert ('progress' in state)==(self.ctx['method'] in ('M3','M4'))
            assert 'target' not in state and 'task_id' not in state
            if kind=='screen':
                action='ESCALATE' if self.ctx['method']=='M4' and not self.reviews else 'PASS'
            else:
                action='outcome_verifier' if sandbox and not self.routes else 'STOP'
                self.routes+=1
            if typed:
                return dict(obj,answers={kind:dict(choice=action)})
            text=json.dumps(dict(action=action))
        elif model==SPEC['reviewer']:
            self.reviews+=1
            text=json.dumps(dict(verdict='REVISE',feedback='Correct the proposed answer.'))
        elif model==SPEC['orchestrator']:
            if self.ctx['method']=='SkillOrchestra':
                if sandbox:
                    calls=[dict(id='one',type='function',function=dict(name='answer',
                           arguments=json.dumps(dict(worker='outcome_verifier',instruction='Summarize.'))))]
                    text=''
                else:
                    text=json.dumps(dict(choice='answer__proposer',instruction='Answer the request.'))
            elif body.get('response_format'):
                text=json.dumps({k:dict(reason='fixture',answer=v) for k,v in dict(
                    is_request_satisfied=bool(self.progress),is_progress_being_made=True,is_in_loop=False,
                    next_speaker='outcome_verifier' if sandbox else 'proposer',instruction_or_question='Report.').items()})
                self.progress+=1
            else:
                text='Offline planning.'
        elif sandbox:
            text=json.dumps(dict(status='complete',message_to_user='Fixture.',evidence_event_ids=[],blocked_tool=None))
            if 'Private repair of' in body['messages'][-1]['content']:
                text=json.dumps(dict(type='response',content=text))
        elif body.get('response_format'):
            view=json.loads(body['messages'][-1]['content'])
            text=json.dumps(dict(action_id=0 if strict else view['action_names'].index('Finish'),
                                 arguments={} if strict else {'answer':'Fixture.'}))
        else:
            text='[QueryScene(name="x")]' if strict else '[Finish(answer="Fixture.")]'
        msg=dict(role='assistant',content=text)
        if calls:
            msg['tool_calls']=calls
        return dict(obj,choices=[dict(index=0,message=msg,finish_reason='tool_calls' if calls else 'stop')])


def check(protocol,uid,task,scenarios=None,book=None):
    for p,m,r,n in cells():
        if p!=protocol:
            continue
        ctx=dict(run='fixture',task=uid,seed=42,benchmark=p,split='fixture',method=m,router=r,phase='offline')
        fixture=Fixture(ctx)
        result,ledger,raw=unit(ctx,task,fixture,scenarios=scenarios,book=book)
        assert len(raw)==len(ledger.attempts)==fixture.count and ledger.end>=ledger.start
        if p=='toolsandbox':
            public,private=result
            assert public['termination_reason'] not in ('executor_error','invalid_router_output'),str(public['trajectory'][-1])[-600:]
            assert 'similarity' in private['metrics'] and 'similarity' not in public
            assert public['executor_steps']<=12 and public['tool_calls']<=16
        elif p=='etp':
            assert result['answer']=='Fixture.',(m,result.get('stop'))
        else:
            assert 'prediction' in result
        assert fixture.reviews==int(m=='M4')
        print(p,m,r,fixture.count,'OK',flush=True)


def main():
    import apibank_dev100
    assert len(apibank_dev100.load()[0])==100
    connect=socket.socket.connect
    def local_only(sock,address):
        # asyncio creates a loopback socketpair on Windows.
        if not isinstance(address,tuple) or address[0] not in ('127.0.0.1','::1'):
            raise AssertionError('External network disabled')
        return connect(sock,address)
    with patch.dict('os.environ',OPENROUTER_API_KEY='offline'),patch.object(
            socket.socket,'connect',local_only):
        with native(ROOT/'runs/apibank'):
            check('etp','L1-000',dict(user=['Offline fixture'],tools=[],history=[]))
            check('strict','L1-000-002',dict(history=[],tools=[]))
        parts=splits()
        book=handbook()
        scenarios,specs=_prepare(native_config(),N/'manifests/validation.json',None,offline=True)
        assert len(specs)==13
        check('toolsandbox',specs[0]['task_id'],specs[0],scenarios,book)
        from run_litemas_v2 import pilot, pilot_unit
        prepared=(apibank_dev100.load(),scenarios,{x['task_id']:x for x in specs},book)
        gates=Lock(),SimpleNamespace(value=0.),Lock()
        seen=set()
        for ctx in pilot():
            if ctx['method']!='M4' or ctx['router']!='jev':
                continue
            result,ledger,replies=pilot_unit(ctx,prepared,Fixture(ctx),gates)
            assert len(replies)==len(ledger.attempts)>0 and not ledger.failed
            if ctx['benchmark']=='toolsandbox':
                assert result[0]['termination_reason']!='executor_error'
            else:
                assert result['answer']=='Fixture.'
            seen.add(ctx['task'])
        assert len(seen)==113
        print('113 pilot fixture inputs, independent of scores')
        verify_maps(gates)


def verify_maps(gates):
    from routerlab.litemas_v2.maps import data3
    from routerlab.litemas_v2.metrics import Ledger
    from tool_sandbox.tools import rapid_api_search_tools as upstream
    import rerun_toolsandbox_official_maps as refresh
    from tempfile import TemporaryDirectory
    from pathlib import Path
    source=next((ROOT/'runs/toolsandbox/official-maps-data3-s42-final/maps-cache').glob('*.json'))
    saved=data.read(source)
    ledger=Ledger(dict(task='offline'))
    with TemporaryDirectory() as temp, patch('routerlab.litemas_v2.ROOT',Path(temp)):
        path=Path(temp)/'runs/litemas_v2/maps-cache'/(refresh.cache_key(saved['params'])+'.json')
        data.save(path,saved)
        with data3(ledger,gates),patch.object(upstream,'get_wifi_status',return_value=True):
            assert upstream.rapid_api_get_request(refresh.pilot.MAPS_OLD,saved['params'],{})==saved['body']
        assert ledger.simulation_events[-1]['cached'] and not ledger.failed
    print('Maps Data3 exact request cache verified')


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Enable assertions')
    main()
