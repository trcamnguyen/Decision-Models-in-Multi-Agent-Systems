"""Measure native ledger prompts on fit-80 only. No API key, network or ETP labels."""
import json
import math
from collections import Counter
import bank_controls as b
from fit_apibank_skill import split


class Offline:
    def __init__(self, actions, *, stalls=0, final_after=None):
        self.actions=iter(actions)
        self.stalls=stalls
        self.final_after=final_after
        self.rounds=0
        self.calls=Counter()
        self.usage=Counter()

    def __call__(self, url, body, headers, timeout):
        worker=body['model']==b.WORKER
        kind='worker' if worker else ('progress' if body.get('response_format') else 'plan')
        self.calls[kind]+=1
        if worker:
            text=next(self.actions,"[Finish(answer='Simulation')]")
        elif kind=='progress':
            stuck=self.rounds<self.stalls
            satisfied=self.final_after is not None and self.rounds>=self.final_after
            text=json.dumps({k:dict(reason='Observed the previous action and the current task state.',answer=v)
                for k,v in dict(is_request_satisfied=satisfied,is_progress_being_made=not stuck,
                is_in_loop=stuck,next_speaker='proposer',instruction_or_question='Perform the next required API action using the available evidence.').items()})
            self.rounds+=1
        else:
            text='Use the available API descriptions. Check the relevant arguments, execute one operation, and verify its result before returning an answer. '*4
        # Size proxy, not a provider tokenizer. The generated text above also
        # changes the size of subsequent native ledger prompts.
        ip=math.ceil(len(json.dumps(body['messages'],ensure_ascii=False).encode())/3.5)
        op=math.ceil(len(text.encode())/3.5)
        self.usage[kind+'_in']+=ip
        self.usage[kind+'_out']+=op
        return dict(id='offline-'+str(sum(self.calls.values())),model=body['model'],
                    provider='PrimeIntellect' if worker else 'PrimaLabs',
                    usage=dict(prompt_tokens=ip,completion_tokens=op,cost=0.),
                    choices=[dict(message=dict(content=text),finish_reason='stop')])


def estimate():
    b.check()
    prepared=b.dev.load()
    fit,_=split(prepared[0])
    source=b.BASE/'dev100_nemotron_v1/jev'
    hashes=b.data.read(source/'locked.json')
    total=Counter()
    for uid in fit:
        f=source/(uid+'.json')
        if b.data.digest(f.read_bytes())!=hashes[uid]:
            raise ValueError('Development input changed')
        prior=b.data.read(f)
        actions=[s['prediction']['call'] or '' for s in prior['steps']]
        env,task=b.development(uid,prepared)
        if task!=prior['initial']:
            raise ValueError('Input mismatch')
        sim=Offline(actions)
        t,ledger,_=b.execute(b.make_context(b.MAG,uid,'estimate'),env,task,sim)
        if not 1<=len(t['steps'])<=10:
            raise ValueError('Budget mismatch')
        total.update(sim.calls)
        total.update(sim.usage)
    per={k:v/len(fit) for k,v in total.items()}
    print('fit',len(fit),'mean', {k:round(v,2) for k,v in per.items()})
    for name,di,do,qi,qo,scale in [('low',.02,.10,.0425,.0625,.8),
                                   ('central',.04,.08,.0425,.0625,1.),
                                   ('stress',.06,.40,.05,.07,2.)]:
        per_task=(di*(per['plan_in']+per['progress_in'])+do*(per['plan_out']+per['progress_out'])+
                  qi*per['worker_in']+qo*per['worker_out'])*scale/1e6
        print(name,'USD per task %.7f, 242 %.5f'%(per_task,per_task*242))


if __name__=='__main__':
    estimate()
