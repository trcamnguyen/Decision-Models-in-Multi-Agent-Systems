"""No paid requests or live tools. Verify the proxy with scripted backend actions."""
import sys
from pathlib import Path
from collections import Counter

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
try:
    from apibank_dev100 import load, check, Replay, call_text, run
finally:
    sys.path.pop(0)


def test_fixture_integrity():
    check()


def test_hidden_inputs_and_dependencies():
    tasks,banks,fixtures=load()
    assert Counter(t['level'] for t in tasks.values())=={1:66,2:17,3:17}
    for uid,t in tasks.items():
        f=fixtures[uid]
        assert set(t['initial'])=={'user','tools'}
        env=Replay(t,banks.get(str(t['level']),{}),f)
        assert env.view()['history']==[]
        if t['level']>1:
            assert list(env.visible)==['ToolSearcher']
            c=f['calls'][0]
            assert env.act(call_text(c['name'],c['arguments']))['output'] is None
        for j,c in enumerate(f['calls']):
            if c['requires']:
                if t['level']>1:
                    env.act(call_text('ToolSearcher',{'keywords':f['search'][j]}))
                assert c['name'] in env.visible
                assert env.act(call_text(c['name'],c['arguments']))['output'] is None
                assert j not in env.done


class Script:
    def __init__(self,fixture):
        self.events=[]
        self.queue=[]
        for i,c in enumerate(fixture['calls']):
            if fixture['search']:
                self.queue.append(call_text('ToolSearcher',{'keywords':fixture['search'][i]}))
            self.queue.append(call_text(c['name'],c['arguments']))
        self.queue.append(call_text('Finish',dict(answer='offline transport check')))

    def generate(self,role,prompt,state):
        assert set(state['task'])=={'user','history','tools','actions_remaining'}
        assert role=='proposer'
        self.events.append(role)
        return self.queue.pop(0)

    def decide(self,contract,state):
        self.events.append(contract.name)
        return 'PASS' if contract.name=='screen' else 'STOP'


def test_all_through_actual_controller():
    tasks,banks,fixtures=load()
    for mode in ('jev','route_only','jev_progress','jev_progress_mask'):
        for uid,t in tasks.items():
            f=fixtures[uid]
            result=run(t,banks.get(str(t['level']),{}),f,Script(f),mode)
            assert result['stop']=='delivered'
            assert result['proxy']==dict(reference_covered=True,repeat_success=0,finish=True,unmatched=0)
