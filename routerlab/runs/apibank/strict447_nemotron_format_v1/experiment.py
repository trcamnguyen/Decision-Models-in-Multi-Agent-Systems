"""Two independent Qwen/Nemotron Strict-447 runs. Only --run accesses OpenRouter."""
from pathlib import Path
import sys,os,io,csv,time,json
from concurrent.futures import ThreadPoolExecutor,as_completed
from contextlib import redirect_stdout
from unittest.mock import patch
OUT=Path(__file__).resolve().parent
DATA=OUT.parent
CONTROL=DATA/'strict447_controls_v1'
sys.path.insert(0,str(CONTROL))
import controls as c
from controls import base,ind,n,wf,inputs,backend,read,save,data
assert __debug__ and base.ROOT==DATA
CAP=.40
n.FLOOR=.16
NEW=" Output only one single-line API call in square brackets. Put the actual tool name directly before the opening parenthesis. Supply its arguments as named parameters. Example of syntax only for a fictional tool: [FindBook(title='Dune')]. Use a tool and values from the task. Do not add explanations or code fences."
ARMS=['progress','structured']
def path(a,u):return OUT/'predictions'/a/(u+'.json')
class Transport(ind.Fresh):
    def __init__(self,m,u,meter):
        assert m=='qwen'
        self.arm=active
        n.Transport.__init__(self,OUT,self.arm,u,ind.Paid(),meter)
class FormatClient(base.PointClient):
    def generate(self,role,prompt,state):
        if role!='review':
            assert prompt==wf.RULES+' '+wf.POOL[role]+wf.FORMAT
            prompt=wf.RULES+' '+wf.POOL[role]+NEW
        if self.transport.arm=='structured':
            return super().generate(role,prompt,state)
        if role=='review': self.reviews+=1
        return backend.Backend.generate(self,role,prompt,state)
def test():
    c.test()
    assert data.digest((CONTROL/'controls.py').read_bytes())==read(CONTROL/'spec.json')['control_script']
    assert 'FindBook' not in json.dumps(inputs)
    def fake(client,role,prompt,state):
        client.events.append(dict(finish='stop',prompt=prompt))
        if role=='review':return '{"verdict":"REVISE","feedback":"Select the available tool."}'
        if 'action_names' in state:return '{"action_id":0,"arguments":{"name":"test"}}'
        return "[QueryScene(name='test')]"
    def dec(client,contract,state):
        assert 'progress' in state
        if contract==wf.SCREEN:return 'ESCALATE' if len(state['drafts'])==1 else 'PASS'
        return 'STOP'
    with patch.dict(os.environ,{'OPENROUTER_API_KEY':'offline'}),patch.object(backend.Backend,'generate',fake),patch.object(backend.Backend,'decide',dec):
        for a in ARMS:
            cl=FormatClient(type('Dry',(),{'entries':[],'arm':a})())
            pred=wf.predict(next(iter(inputs.values())),cl,'jev',6)
            assert cl.reviews==1 and pred['termination']=='STOP'
            assert cl.events[0]['prompt'].endswith(NEW) and cl.events[1]['prompt']==wf.REVIEW
            assert ('sr_rendered' in cl.events[-1])==(a=='structured')
            assert cl.events[-1]['prompt'].endswith(NEW)==(a=='progress')
    print('Verified prompts, reviewer and SR paths',n.MODEL,ind.MODELS['qwen'],flush=True)
def protocol():
    return dict(arms=ARMS,cap=CAP,floor=n.FLOOR,expert_format=NEW,model=ind.MODELS['qwen'],router=n.MODEL,
        reviewer=backend.REVIEWER,limit=base.BUDGET,inputs=data.digest((base.HERE/'inputs.json').read_bytes()),
        sources={str(p.name):data.digest(p.read_bytes()) for p in map(Path,[__file__,base.__file__,c.__file__,wf.__file__,n.__file__,ind.__file__,base.edit.__file__,base.progress.__file__])})
def run():
    global active
    test()
    if (OUT/'spec.json').exists():assert protocol()==read(OUT/'spec.json')
    else:save(OUT/'spec.json',protocol())
    if (OUT/'meter.json').exists():
        old=read(OUT/'meter.json')
        assert not old['unknown'] and not old['inflight']
    n.load_dotenv(DATA.parents[1]/'.env')
    assert os.getenv('OPENROUTER_API_KEY')
    meter=base.Meter(OUT,CAP)
    print('balance',meter.current,'cap',CAP,flush=True)
    assert meter.current>=n.FLOOR+CAP-meter.state['cost']
    base.Transport=Transport
    base.PointClient=FormatClient
    base.tracepath=lambda m,u:path(active,u)
    for active in ARMS:
        todo=[u for u in inputs if not path(active,u).exists()]
        if not todo:continue
        with ind.backbone('qwen'):
            def point(u):base.predict('qwen',u,inputs[u],meter)
            point(todo.pop(0))
            print(active,'passed first point, remaining',len(todo),flush=True)
            with ThreadPoolExecutor(max_workers=22) as pool:
                jobs=[pool.submit(point,u) for u in todo]
                try:
                    for i,f in enumerate(as_completed(jobs),448-len(todo)):
                        f.result()
                        if i%50==0 or i==447:print(active,i,meter.state['cost'],flush=True)
                except BaseException:
                    for j in jobs:j.cancel()
                    raise
        assert all(path(active,u).exists() for u in inputs)
    meter.current=n.balance()
    meter.persist()
    print('done',meter.state,meter.current,flush=True)
if __name__=='__main__':
    if sys.argv[1:]==['--run']:run()
    else:test()
