"""No credentials, network, upstream resources or inference needed."""
from pathlib import Path
from types import SimpleNamespace
import sys
from copy import deepcopy
import pytest
from routerlab.apibank import episode
from routerlab.apibank.data import read

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
try:
    from audit_apibank_etp import evidence, secondary, equivalent_effect
finally:
    sys.path.pop(0)


def p(name, i=20):
    return SimpleNamespace(target={'api_name':name},episode=f'L1-{i:03}',level=1,schemas=(name,))


def event(name):
    return dict(name=name,arguments={},before='a',after='b',exception=None,output='success')


def test_frozen_ids():
    rows=read(Path(__file__).resolve().parents[1]/'manifests/apibank_etp_s42_v1.json')['episodes']
    assert len({r['episode'] for r in rows})==150
    retained=[r for r in rows if not r['excluded']]
    assert len(retained)==78 and sum(r['points'] for r in retained)==209
    assert sum('ground_truth' in r['excluded'] for r in rows)==33


def test_private_context_is_not_input():
    point=p('A')
    point.history=[dict(role='User',text='goal'),dict(role='AI',text='bad'),
                   dict(role='API',output='bad'),dict(role='User',text='detail')]
    assert episode.public([point],{1:{'A':'schema'}})==dict(user=['goal','detail'],tools=['schema'])


def test_action_and_delivery():
    env=episode.Environment.__new__(episode.Environment)
    env.visible={}
    env.history=[]
    env.answer=None
    for raw in (None,"[Unknown(a=1)]","[Finish(answer='')]","[Finish(answer='yes')] [Other()]"):
        assert env.act(raw)['exception']
        assert env.answer is None
    assert env.act("[Finish(answer='answer')]")['answer']==env.answer=='answer'


@pytest.mark.parametrize('mode', ['single','fixed','route_only','jev'])
def test_closed_loop(monkeypatch,mode):
    class FakeEnv:
        def __init__(self,level,initial):
            self.history=[]
            self.answer=None
        def view(self):
            return dict(history=deepcopy(self.history))
        def act(self,text):
            if text.startswith('[Finish'):
                self.answer='actual'
            else:
                assert text=='[Read()]'
                self.history.append('actual')
            return dict(name='dummy')
    class FakeBackend:
        def __init__(self):
            self.events=[]
        def generate(self,role,prompt,state):
            self.events.append(state)
            return "[Finish(answer='actual')]" if state['task']['history']==['actual'] else '[Read()]'
        def decide(self,contract,state):
            return 'PASS' if contract.name=='screen' else 'STOP'
    monkeypatch.setattr(episode,'Environment',FakeEnv)
    trace=episode.run_episode({},1,FakeBackend(),mode)
    assert trace['answer']=='actual'
    assert len(trace['steps'])==2


def test_actions_and_final_evidence():
    a=event('DeleteAlarm')
    pts=[p('DeleteAlarm')]
    assert evidence(pts,[a],[a],None)=='verified_effect'
    assert evidence(pts,[],[a],'Done')=='missing_effect'
    assert evidence(pts,[a,a],[a],'Done')=='review_effect'
    assert evidence(pts,[dict(a,after='other')],[a],None)=='review_effect'
    assert evidence(pts,[dict(a,exception='error')],[a],None)=='missing_effect'
    b=event('EmailReminder')
    assert not equivalent_effect(b,b)
    q=dict(event('QueryStock'),before=None,after=None)
    assert evidence([p('QueryStock')],[q],[q],None)=='no_reply'
    assert evidence([p('QueryStock')],[],[q],'123')=='no_source'
    assert evidence([p('QueryStock')],[q],[q],'123')=='review_reply'


def test_secondary_cannot_rescue_or_delete_steps():
    row={'steps':[{'action':{'name':'Finish'},'prediction':{'call':"[Finish(answer='a')]"}}]}
    out=secondary([p('QueryBalance')],row,None)
    assert out['points']==1 and out['matches']==0 and out['reasons']==['missing_position']
