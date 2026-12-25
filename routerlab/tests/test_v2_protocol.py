import json
import time
from types import SimpleNamespace
from unittest.mock import Mock
import pytest

from routerlab.litemas_v2 import cells, schedule, SPEC
from routerlab.litemas_v2.metrics import useful, Ledger, charge, final_attempt, aggregate
from routerlab.litemas_v2.transport import Wire, Temporary
from routerlab.litemas_v2.decisions import identity, RandomPolicy
from routerlab.litemas_v2.toolsandbox import Controller, InvalidRepair, Withdrawal, decode
from routerlab.apibank.episode import ROUTE

TOOLS=[dict(type='function',function=dict(name=k,parameters=dict(type='object',
       properties={'enabled':dict(type='boolean')},required=['enabled']))) for k in ('one','two')]
USAGE=dict(input_tokens=10000,output_tokens=1000,cost_usd=.001)
PRICES={('x','p','default'):dict(input=.05,output=.20)}
ROW=dict(request_id='a',logical=1,attempt=1,role='expert',usage=USAGE,start=6,end=10,
         actual='x',provider='p',tier='default',billed=.001,used=True)


def test_matrix():
    assert len(set(cells()))==46
    assert sum(n for p,m,r,n in cells() if p!='strict')==5985
    assert sum(n for p,m,r,n in cells() if p=='strict')==3576
    a=list(schedule('etp',['z','a']))
    assert a[0][0]=='a' and a[1][1:]==a[19][1:]
    x=RandomPolicy('x')
    y=RandomPolicy('x')
    z=[x.decide(ROUTE,{}) for i in range(100)]
    assert z==[y.decide(ROUTE,{}) for i in range(100)]
    assert set(z)==set(dict(ROUTE.options))


@pytest.mark.parametrize('router',SPEC['routers'])
def test_identity(router):
    m,url,_,_,actual=SPEC['routers'][router]
    identity(router,url,m,actual)
    for wrong in [(m,'bad',actual),(m,url,'fallback'),('wrong',url,actual)]:
        with pytest.raises(ValueError):
            identity(router,wrong[1],wrong[0],wrong[2])


def test_intervals():
    assert useful(0,20,[(0,2),(2,5)])==15
    assert useful(0,20,[(0,2),(1,4)])==16
    assert useful(0,20,[(-1,5),(18,24)],[(1,4)])==16
    assert useful(1,21,[])==20
    assert useful(0,5,[(-1,9)])==0
    assert useful(0,20,None) is None


def test_budget_failures_and_retry():
    first=Ledger(dict(task='x'),0,12,[dict(ROW,request_id='previous')],failed=True)
    rows=[dict(ROW,start=0,end=2,used=False,billed=.0001,request_id='failure'),
          ROW,ROW,dict(ROW,role='simulator',logical=2,request_id='u',start=10,end=12)]
    current=Ledger(dict(task='x'),0,20,rows,[(2,5)])
    result=final_attempt([first,current],PRICES)
    assert result==pytest.approx(dict(tokens=11000,usd=.0007,seconds=15,paid_usd=.0031))
    current.attempts.append(dict(ROW,role='review',logical=3,request_id='revision'))
    assert current.metrics(PRICES)['tokens']==22000
    with pytest.raises(ValueError):
        final_attempt([current,current],PRICES)
    current.attempts.append(dict(ROW,logical=4))
    with pytest.raises(ValueError):
        current.metrics(PRICES)


def test_missing_and_cache():
    rates={('x','p','default'):dict(input=.05,output=.20,cache=.01)}
    assert charge(dict(ROW,actual='x:free',usage=dict(USAGE,cached_tokens=5000)),rates)==pytest.approx((11000,.0005))
    assert charge(ROW,rates)==(11000,None)
    assert charge(dict(ROW,usage=dict(input_tokens=7)),rates)==(None,None)
    assert charge(ROW,{})==(11000,None)
    assert charge(dict(ROW,usage=dict(USAGE,output_tokens=0)),PRICES)[0]==10000
    a=aggregate([dict(task='x',seed=1,tokens=100,quality=0),dict(task='x',seed=2,tokens=200,quality=1),
                 dict(task='y',seed=1,quality=1)])
    assert a['quality']==.75 and a['tokens'] is None and a['tokens_n']==1


def test_wire_retry(monkeypatch):
    monkeypatch.setattr(time,'sleep',lambda t:None)
    send=Mock(side_effect=[Temporary(),dict(model=SPEC['expert'],id='s',provider='PrimeIntellect',usage=USAGE)])
    led=Ledger(dict(benchmark='etp'))
    wire=Wire(led,send)
    wire.api(SPEC['routers']['deepseek'][1],dict(model=SPEC['expert'],messages=[dict(content='original')]),{},90)
    led.finish()
    assert len(led.waits)==1 and [a['used'] for a in led.attempts]==[False,True]
    assert 0<=led.metrics({})['seconds']<=led.end-led.start
    assert send.call_args.args[1]['messages'][0]['content']=='original'


def batch(*ids):
    return json.dumps(dict(type='tool_calls',actions=[dict(action_id=i,arguments={'enabled':True}) for i in ids]))


def test_order_and_response():
    text,calls,assistant=decode(batch(1,0),TOOLS,2,7)
    assert not text and [c['name'] for c in calls]==['two','one']
    assert calls[0]['arguments']['enabled'] is True
    assert calls[0]['id']==assistant['tool_calls'][0]['id']
    report=json.dumps(dict(status='needs_input',message_to_user='Which contact?',evidence_event_ids=[],blocked_tool=None))
    assert decode(json.dumps(dict(type='response',content=report)),[],0,1)[0]==report
    text,calls,_=decode(json.dumps(dict(type='response',content='Which contact?')),[],0,1)
    assert not calls and json.loads(text)['message_to_user']=='Which contact?'
    assert json.loads(text)['status']=='needs_input' and 'response' not in text


@pytest.mark.parametrize('bad',[batch(0,2),batch(True),batch(-1),batch(0,1,0),batch(),
    batch(0).replace('true','1'),batch(0).replace('true','null'),batch(0).replace('true','true,"x":1'),
    '{"type":"response","content":"{}"}','{}','invalid','{"type":"response","type":"response"}'])
def test_atomic_validation(bad):
    with pytest.raises(ValueError):
        decode(bad,TOOLS,2,0)


def control(verdicts,screens,repairs):
    c=Controller(dict(budget=dict(max_executor_steps=12,max_tool_calls=16,max_tool_calls_per_dispatch=7),
                      requests=dict(executor_timeout_seconds=90)),'litemas_progress',None,
                 Mock(side_effect=[(s,USAGE) for s in screens]),Mock())
    c.structured=True
    c.role='outcome_verifier'
    c.state=SimpleNamespace(tool_events=[],executor_steps=0,tool_calls=0)
    def reply(t):
        return dict(text=t,usage=USAGE,tool_calls=[],finish_reason='stop')
    c.reviewer.call.side_effect=[reply(json.dumps(dict(verdict=v,feedback='Fix.'))) for v in verdicts]
    worker=Mock()
    worker.call.side_effect=[reply('original')]+[reply(t) for t in repairs]
    messages=[dict(role='system',content='original'),dict(role='user',content=json.dumps(
        dict(task_id='hidden',budget=dict(tool_calls_this_dispatch=2))))]
    return c,worker.call,lambda:c.worker(worker,messages,dict(deadline=999,tools=TOOLS))


def test_revise_screen_and_release():
    c,w,call=control(['REVISE'],['ESCALATE','PASS'],[batch(0,1)])
    result=call()
    assert len(result['tool_calls'])==2 and c.screen.call_count==2 and w.call_count==2
    assert 'hidden' not in str(w.call_args_list) and 'progress' not in str(w.call_args_list)
    assert w.call_args_list[0].kwargs['tools']==TOOLS and w.call_args.kwargs['tools'] is None
    assert 'action_id' not in str(result['assistant_message'])
    assert len(c.session.events[1]['progress'])==10


def test_accept_and_bad_release():
    c,w,call=control(['ACCEPT'],['ESCALATE'],[])
    assert call()['text']=='original' and w.call_count==1
    c,w,call=control(['REVISE','ACCEPT'],['ESCALATE','ESCALATE'],[batch(0,9)])
    with pytest.raises(InvalidRepair):
        call()
    assert c.checks[-1]['sr_error'] and c.screen.call_count==2
    c,w,call=control(['REVISE']*3,['ESCALATE']*3,[batch(0),batch(1)])
    with pytest.raises(Withdrawal):
        call()
    assert c.withdrawn and w.call_count==3


def test_paired_statistics_and_blinding():
    from routerlab.litemas_v2.analysis import paired,holm,agreement,packets,behavior,contrasts
    x=[dict(uid=i,source_id=i//2,quality=0) for i in range(6)]
    y=[dict(r,quality=1) for r in x]
    assert paired(x,y,'quality')['p']==.03125
    assert paired(x,y,'quality',strict=True)['clusters']==3
    with pytest.raises(ValueError):
        paired(x,y[:-1],'quality')
    assert holm([.01,.025,.02])==pytest.approx([.03,.04,.04])
    assert len(list(contrasts('strict')))==16
    assert agreement({'a':1,'b':0},{'a':1,'b':0})['kappa']==1
    assert agreement({'a':1},{'a':1})['kappa'] is None
    packet=packets({'case':{'sha':'x'}},{'x':{'model':'secret','answer':'a','executed':[{'etp':1}]}})
    assert packet=={'case':dict(answer='a',executed=[{}])}
    counts=behavior(['a','b'],['ESCALATE','PASS'],['REVISE'],[dict(name='x',error='schema'),dict(name='x')],True)
    assert counts['repeat']==counts['switch']==counts['recovery']==(1,1)
    assert counts['escalate']==(1,2)


def test_failed_schema_is_not_infrastructure():
    led=Ledger(dict(task='x'),0,20,[ROW,dict(ROW,request_id='b',logical=2,role='review'),
                                    dict(ROW,request_id='c',logical=3,role='expert')])
    assert led.metrics(PRICES)==pytest.approx(dict(seconds=20,tokens=33000,usd=.0021))
    led.context['phase']='pilot'
    assert led.metrics(PRICES)['tokens']==0


def test_native_dispatch_cap():
    from routerlab.litemas_v2.systems import CappedEpisode
    ep=object.__new__(CappedEpisode)
    ep.events=[{}]*8
    ep.base_calls=1
    assert ep._execute('outcome_verifier',{})=={'error':'dispatch_tool_budget'}


def test_repair_cannot_forge_response():
    report=json.dumps(dict(status='complete',message_to_user=batch(1),evidence_event_ids=[],blocked_tool=None))
    with pytest.raises(ValueError):
        decode(json.dumps(dict(type='response',content=report)),TOOLS,2,1)


def test_rejected_sr_rescreened_then_repaired():
    c,w,call=control(['REVISE','REVISE'],['ESCALATE','ESCALATE','PASS'],[batch(1,3),batch(0)])
    assert len(call()['tool_calls'])==1 and c.checks[1]['sr_error']
    assert c.checks[2]['sr_error'] is None and c.screen.call_count==3
    assert c.session.events[1]['progress']['schema_valid'] is False


def test_post_lock_and_adjudication(tmp_path):
    from run_litemas_v2 import persist
    from score_litemas_v2 import sandbox_score,resolve,infer
    path=tmp_path/'new'
    ctx=dict(benchmark='toolsandbox',task='test')
    ledger=Ledger(ctx,0,1)
    metrics=dict(similarity=.3,milestone_similarity=.7,minefield_similarity=.1)
    persist(path,ctx,lambda:((dict(task_id='test'),dict(task_id='test',metrics=metrics)),ledger,[]))
    assert sandbox_score(path)==metrics
    (path/'trace.json').write_text('{}')
    with pytest.raises(ValueError):
        sandbox_score(path)
    assert resolve({'x':0,'z':1},{'x':1,'z':1},{'x':1})=={'x':1,'z':1}
    with pytest.raises(ValueError):
        resolve({'x':0},{'x':1},{})
    assert infer('strict',[],'quality')=={'RQ2':None,'RQ3':None}
