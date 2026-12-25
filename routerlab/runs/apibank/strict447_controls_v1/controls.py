"""Progress and Instruction Only controls for strict447_sr_v1. No changes to SR files."""
import sys, os, csv, json, time, collections, io
from concurrent.futures import ThreadPoolExecutor,as_completed
from pathlib import Path
from contextlib import redirect_stdout
HERE=Path(__file__).resolve().parent
SR=HERE.parent/'strict447_sr_v1'
sys.path.insert(0,str(SR))
import run as base
from run import backend,ind,n,wf,read,save,data,revision
assert base.HERE==SR
original=read(SR/'spec.json')
CAP=.90
inputs=read(SR/'inputs.json')
arms=('progress','instruction')
rows=[(m,a) for m in ('qwen','ministral') for a in arms]
def repaired(role,state):
    ds=state['drafts']
    return role!='review' and bool(ds) and ds[-1].get('verdict')=='REVISE'
def instruction(role):
    return wf.RULES+' '+wf.POOL[role]+revision.REPAIR+wf.FORMAT
class Control(base.PointClient):
    def generate(self,role,prompt,state):
        if role=='review':
            self.reviews+=1
        elif repaired(role,state):
            assert state['drafts'][-1]['author']==role and state['drafts'][-1]['feedback']
            if self.transport.arm=='instruction':
                prompt=instruction(role)
        return backend.Backend.generate(self,role,prompt,state)
class Transport(ind.Fresh):
    def __init__(self,m,u,meter):
        self.arm=arm
        n.Transport.__init__(self,HERE,m+'_'+arm,u,ind.Paid(),meter)
def path(m,a,u):return HERE/'predictions'/(m+'_'+a)/(u+'.json')
def test():
    base.test()
    assert data.digest((SR/'run.py').read_bytes())==original['script']
    assert data.digest((SR/'inputs.json').read_bytes())==original['inputs']
    assert data.digest((SR/'scores.csv').read_bytes())=='4f08ad5bdc565727055898abde9b2d7f353ee49120abf000f375ce44f4c45c5d'
    assert base.BUDGET==original['limit']==6 and ind.MODELS==original['models']
    assert original['reviewer']==backend.REVIEWER and original['router']==n.MODEL
    assert len(inputs)==447 and collections.Counter(k[:2] for k in inputs)=={'L1':158,'L2':44,'L3':245}
    probe={'drafts':[dict(author='binder',verdict='REVISE',feedback='fix')]}
    ordinary=wf.RULES+' '+wf.POOL['binder']+wf.FORMAT
    with ind.patch.dict(os.environ,{'OPENROUTER_API_KEY':'offline-test'}),ind.patch.object(backend.Backend,'generate',lambda self,r,p,s:p):
        for a in arms:
            c=Control(type('Dry',(),{'arm':a})())
            assert c.generate('binder',ordinary,{'drafts':[]})==ordinary
            assert c.generate('binder',ordinary,probe)==(instruction('binder') if a=='instruction' else ordinary)
            assert c.generate('review',wf.REVIEW,probe)==wf.REVIEW and c.reviews==1
    print('Verified SR hashes, 447 inputs, models, same prompts except REVISE instruction, 6 generations per point.')
def run():
    global arm
    test()
    spec=dict(original,cap=CAP,controls=arms,control_script=data.digest(Path(__file__).read_bytes()))
    spec['controls']=list(arms)
    f=HERE/'spec.json'
    if f.exists():assert read(f)==spec
    else:save(f,spec)
    n.load_dotenv(base.ROOT.parents[2]/'.env')
    assert os.getenv('OPENROUTER_API_KEY')
    # Reuse the exact generation, billing, provider and per-point policy from SR.
    base.Transport=Transport
    base.PointClient=Control
    base.tracepath=lambda m,u:path(m,arm,u)
    meter=base.Meter(HERE,CAP)
    print('balance',round(meter.current,6),'cap',CAP)
    if meter.current<.16+CAP-meter.state['cost']:raise RuntimeError('Insufficient reserve')
    for m,arm in rows:
        left=[u for u in inputs if not path(m,arm,u).exists()]
        if not left:continue
        print('starting',m,arm,len(left),n.now())
        with ind.backbone(m):
            base.predict(m,left[0],inputs[left[0]],meter)
            with ThreadPoolExecutor(max_workers=12) as pool:
                pending=[pool.submit(base.predict,m,u,inputs[u],meter) for u in left[1:]]
                try:
                    for f in as_completed(pending):f.result()
                except BaseException:
                    for f in pending:f.cancel()
                    raise
        print('complete',m,arm,meter.state['cost'],n.now())
    meter.current=n.balance()
    meter.persist()
    print('finished',meter.state,'balance',meter.current)
if __name__=='__main__':
    assert __debug__
    {'run':run,'test':test}[sys.argv[1]]()
