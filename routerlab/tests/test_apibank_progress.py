"""Offline integration tests for progress, routing contracts and shared budget."""
from pathlib import Path
from types import SimpleNamespace
import sys
import pytest

from routerlab.apibank import episode, progress, workflow

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
try:
    import run_apibank_dev100 as cli
finally:
    sys.path.pop(0)


def view():
    return dict(user=['lookup'],tools=[dict(name='Get',input_parameters={
        'n':dict(type='integer',required=True),'code':dict(type='string')})],
        history=[],actions_remaining=10)


def draft(text, author='proposer',released=True):
    return dict(author=author,call=text,released=released)


A="[Get(n='1', code='ID')]"
B="[Get(code='ID', n=1)]"
BAD="[Get(wrong='1')]"


def test_public_features():
    task=view()
    task['history']=[dict(name='Get',arguments=dict(code='ID',n=1),exception='rejected')]
    ds=[draft(A),draft(B)]
    p=progress.features(dict(task=task,drafts=ds),24,1)
    assert p['previous_execution_failed'] and p['schema_valid']
    assert p['argument_change_count']==0 and p['consecutive_same_drafts']==2
    assert p['remaining_task_budget']==24 and p['previous_review_count']==1
    assert set(dict(progress.route_options(ds,p)))=={'STOP','binder','verifier'}
    ds.append(draft("[Get(n=1, code='id')]"))
    p=progress.features(dict(task=task,drafts=ds),23,1)
    assert p['argument_change_count']==1 and not p['previous_execution_failed']
    assert progress.route_options(ds,p)==episode.ROUTE.options


@pytest.mark.parametrize('text,error',[
    ('not a call','format'),('[Foo()]','unavailable_tool'),(BAD,'unexpected_argument'),
    ('[Get()]','missing_argument'),("[Get(n='bad')]",'invalid_type'),
    ("[Finish(answer=' ')]",'invalid_finish'),("[Finish(answer='yes')]",None)])
def test_mask_errors_and_reset(text,error):
    ds=[draft(text),draft(text)]
    p=progress.features(dict(task=view(),drafts=ds),27,0)
    assert p['error_type']==error
    assert set(dict(progress.route_options(ds,p)))==({'binder','verifier'} if error else {'binder','verifier','STOP'})
    ds[0]['released']=False
    assert progress.route_options(ds,p)==episode.ROUTE.options
    ds[0]=draft(text,'binder')
    p=progress.features(dict(task=view(),drafts=ds),27,0)
    assert progress.route_options(ds,p)==episode.ROUTE.options


class Script:
    def __init__(self,outputs,decisions):
        self.events=[]
        self.choices=iter(decisions)
        self.outputs=iter(outputs)

    def generate(self,role,prompt,state):
        assert 'progress' not in state
        self.events.append((role,state))
        return next(self.outputs)

    def decide(self,contract,state):
        self.events.append((contract.name,state))
        return next(self.choices)


def test_review_and_generation_accounting():
    client=Script([BAD,'{"verdict":"REVISE","feedback":"repair"}',A],['ESCALATE','PASS','STOP'])
    policy=progress.ProgressBackend(client,True)
    result=workflow.predict(view(),policy,'jev')
    assert result['call']==A
    assert [e[0] for e in client.events]==['proposer','screen','review','proposer','screen','next_action']
    p=policy.decisions[-1]['progress']
    assert (p['revision_count'],p['previous_review_count'],p['remaining_task_budget'])==(1,1,27)
    assert policy.remaining==27


def test_mask_rejects_out_of_contract_answer():
    client=Script([BAD,BAD],['PASS','proposer','PASS','STOP'])
    with pytest.raises(ValueError,match='outside'):
        workflow.predict(view(),progress.ProgressBackend(client,True),'jev')


@pytest.mark.parametrize('method',progress.METHODS)
def test_real_adapter_wire_contract(monkeypatch,method):
    monkeypatch.setenv('OPENROUTER_API_KEY','offline-test')
    meter=SimpleNamespace(reserve=lambda:None,finish=lambda event:None)
    client=cli.base.Backend114(meter)
    requests=[]
    choices=iter(['PASS','proposer','PASS','binder','PASS','STOP'])
    def transport(url,payload,headers,timeout):
        requests.append(payload)
        name=next(iter(payload['questions']))
        return {'answers':{name:{'choice':next(choices)}},'usage':{'cost':0}}
    for adapter in client.adapters.values():
        adapter.transport=transport
    outputs=iter([BAD,BAD,A])
    def gen(role,prompt,state):
        assert 'progress' not in state
        return next(outputs)
    client.generate=gen
    policy=client if method=='jev' else progress.ProgressBackend(client,method=='jev_progress_mask')
    assert workflow.predict(view(),policy,'jev')['call']==A
    assert len(requests)==6
    assert all(('progress' in p['state'])==(method!='jev') for p in requests)
    assert all(p['model']=='typesafe/jev-1.14' for p in requests)
    options=[list(p['questions']['next_action']['criteria']) for p in requests[1::2]]
    full=list(dict(episode.ROUTE.options))
    assert options==[full,['binder','verifier'] if method=='jev_progress_mask' else full,full]
    assert client.adapters['next_action'].contract==episode.ROUTE


def test_no_extra_generation_at_cap():
    backend=Script([BAD]*6,['PASS','proposer','PASS','binder','PASS','proposer',
                             'PASS','binder','PASS','proposer','PASS'])
    policy=progress.ProgressBackend(backend, True)
    result=workflow.predict(view(),policy,'jev')
    assert result['termination']=='budget'
    assert policy.remaining==24 and len(policy.decisions)==11


def test_offline_batch_resume(tmp_path,monkeypatch):
    tasks,banks,fixtures=cli.dev.load()
    uid=next(iter(tasks))
    sample=({uid:tasks[uid]},banks,fixtures)
    calls=[]
    def factory(meter):
        calls.append(1)
        client=Script(["[Finish(answer='x')]"],['PASS','STOP'])
        def gen(role,prompt,state):
            client.events.append({'kind':role,'usd':0})
            return "[Finish(answer='x')]"
        def decide(contract,state):
            client.events.append({'kind':contract.name,'usd':0})
            return next(client.choices)
        client.generate,client.decide=gen,decide
        return client
    monkeypatch.setattr(cli,'load_dotenv',lambda *a:None)
    monkeypatch.setattr(cli.base,'Backend114',factory)
    monkeypatch.setattr(cli.runner,'Meter',lambda:None)
    for _ in range(2):
        cli.collect(sample,cli.METHODS,1.5,tmp_path)
    assert len(calls)==3
    for mode in cli.METHODS:
        summary=cli.read(tmp_path/mode/'summary.json')
        assert summary['decisions']==2 and summary['reference_covered']==0
    with pytest.raises(AssertionError):
        cli.collect(sample,cli.METHODS,2.,tmp_path)


@pytest.mark.parametrize('method',progress.METHODS[1:])
def test_global_limit_on_validation(method):
    tasks,banks,fixtures=cli.dev.load()
    uid=next(iter(tasks))
    class Busy:
        def __init__(self):
            self.events=[]
            self.n=0

        def generate(self,role,prompt,state):
            self.n+=1
            self.events.append(role)
            return f"[Fake(n={self.n})]"

        def decide(self,contract,state):
            self.events.append(contract.name)
            assert state['progress']['remaining_task_budget']==30-self.n
            return 'PASS' if contract.name=='screen' else 'binder'
    backend=Busy()
    result=cli.dev.run(tasks[uid],{},fixtures[uid],backend,method)
    assert backend.n==30 and result['stop']=='generation_limit'
    assert len(result['steps'])==5
    assert all(len(s['prediction']['drafts'])==6 for s in result['steps'])
    assert result['decisions'][-1]['progress']['remaining_task_budget']==0
    assert all(not d['masked'] for d in result['decisions'])

