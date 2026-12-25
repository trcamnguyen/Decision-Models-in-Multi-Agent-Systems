"""Offline integration with real AutoGen, upstream SkillOrchestra and local Replay."""
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import bank_controls as b
import bank_skill_learning as learn
import bank_skill_control as policy
from estimate_bank_controls import Offline
from skillorchestra.core.traces import ExecutionStep, ExecutionTrace, ExplorationBundle


class Fake:
    def __init__(self, routes=(), workers=()):
        self.routes = iter(routes)
        self.workers = iter(workers)
        self.n = 0
        self.schema = set()

    def structured(self, data):
        name = data['schema']['title']
        self.schema.add(name)
        prompt = data['prompt']
        if name=='SkillDiscoveryOutput':
            mode = re.search(r'for stage (\w+) only',prompt)[1]
            return dict(categories=[dict(stage=mode, name='test', skills=[
                dict(id=mode+'.test.'+i,name=i,description='sample '+i,indicators=[i]) for i in ('a','b')])])
        if name=='SkillIdentificationOutput':
            ids = re.findall(r'- (\w+\.test\.[ab]):',prompt)
            return dict(active_skills=[dict(skill_id=k,weight=1.) for k in ids])
        if name not in ('MergeOutput','SplitOutput','ModeInsightOutput','ProfileSummaryOutput'):
            raise AssertionError(name)
        return {}

    def __call__(self,url,body,headers,timeout):
        self.n+=1
        worker=body['model']==b.WORKER
        if worker:
            text=next(self.workers,"[Finish(answer='ok')]")
        else:
            data=json.loads(body['messages'][1]['content'])
            if 'schema' in data:
                result=self.structured(data)
            elif 'handbook' in data:
                key=next(iter(data['handbook']['answer']['skills']))
                result=dict(mode='answer',weights={key:1},instruction='Answer')
            else:
                result=dict(choice=next(self.routes),instruction='Use the evidence')
            text=json.dumps(result)
        return dict(id='offline-'+str(self.n),model=body['model'],
            provider='PrimeIntellect' if worker else 'PrimaLabs',
            usage=dict(prompt_tokens=20,completion_tokens=4,cost=.00001234567),
            choices=[dict(message=dict(content=text),finish_reason='stop')])


def samples():
    rows=[]
    for i in range(10):
        traces=[]
        for mode,roles in b.so.ROLES.items():
            for j,role in enumerate(roles):
                aid = mode+'__'+role
                s=ExecutionStep(mode=mode,agent_id=aid,model_name=b.WORKER,input_text='request',
                    output_text='action',observation='seen',prompt_tokens=100,completion_tokens=22,
                    cost_usd=.00001111+j*.00000001,metadata={'replayed':False})
                traces.append(ExecutionTrace(query_id=str(i),query='a',steps=[s],final_answer='result',
                    task_success=(j==0),varied_mode=mode,varied_agent_id=aid,metadata={'pivot':0}))
        rows.append(ExplorationBundle(query_id='T'+str(i),query='a',trajectories=traces))
    return rows


class Controls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        b.check()
        cls.prepared=b.dev.load()
        cls.fit,cls.val=learn.split(cls.prepared[0])
        cls.uid=cls.fit[0]

    def execute(self,send,method=b.MAG,phase='estimate',**kw):
        return b.execute(b.make_context(method,self.uid,phase),*b.development(self.uid,self.prepared),
                         send,b.run_mag if method==b.MAG else policy.run_skill,**kw)[0]

    def test_native_caps_and_replanning(self):
        sim=Offline(['[Missing()]']*10)
        t=self.execute(sim)
        self.assertEqual((len(t['steps']),t['stop']),(10,'limit'))
        self.assertEqual(sim.calls['plan'],2)
        sim=Offline(['[Missing()]']*10,stalls=3)
        t=self.execute(sim)
        self.assertGreater(sim.calls['plan'],2)
        self.assertTrue(3<len(t['steps'])<=10)
        self.assertEqual(self.execute(Offline(['[Missing()]'],final_after=1))['stop'],'ledger_final')
        self.assertEqual(self.execute(Offline([]))['stop'],'delivered')

    def test_branch_replays_exact_prefix(self):
        route=['verify__binder','act__proposer','answer__proposer']
        send=Fake(route,['[Draft()]','[Missing()]'])
        t=self.execute(send,b.SKILL,'explore')
        self.assertEqual((len(t['steps']),len(t['dispatches']),send.n),(2,3,6))
        other=Fake(['answer__proposer'],['[Missing()]'])
        alt=self.execute(other,b.SKILL,'explore',branch=(1,t))
        self.assertEqual(other.n,3)
        self.assertEqual(alt['dispatches'][1]['worker'],'binder')
        self.assertTrue(alt['dispatches'][0]['replayed'])
        self.assertEqual(alt['dispatches'][1]['drafts'],t['dispatches'][1]['drafts'])
        t['dispatches'][1]['task']['user']=['unexpected']
        with self.assertRaises(ValueError):
            self.execute(Fake(),b.SKILL,'explore',branch=(1,t))

    def test_cost_weight_and_evidence(self):
        entry=dict(skills={'a':{},'b':{}},profiles={
            'a':dict(usd=.00001012,means={'a':.9,'b':.1}),
            'b':dict(usd=.00001011,means={'a':.1,'b':.9})})
        self.assertEqual(policy.choose(entry,{'a':1,'b':1})[0],'b')
        self.assertEqual(policy.choose(entry,{'a':3,'b':1})[0],'a')
        for weights in ({'c':1},{},{'b':float('nan')},{'a':-1}):
            with self.assertRaises(ValueError):
                policy.choose(entry,weights)

    def test_no_cross_split_or_empty_learning(self):
        schedule=policy.openings(self.prepared,self.fit)
        self.assertEqual(len(schedule),40)
        self.assertEqual(set(schedule.values()),{'search','act','verify'})
        self.assertFalse(set(schedule)&set(self.val))
        with self.assertRaises(ValueError):
            b.make_context(b.SKILL,self.uid)
        with self.assertRaises(ValueError):
            self.execute(Fake(),b.SKILL,'select')
        with self.assertRaises(ValueError):
            learn.bundles(self.prepared,self.val)
        with self.assertRaises(ValueError):
            learn.learn([],None)

    def test_worker_limits(self):
        routes = ['verify__binder']*5+['act__binder']
        fake = Fake(routes*5,["[Missing(i="+str(i)+")] " for i in range(30)])
        trace = self.execute(fake,b.SKILL,'explore')
        self.assertEqual((trace['generations'],len(trace['steps']),trace['stop']),(30,5,'generation_limit'))
        with self.assertRaises(ValueError):
            self.execute(Fake(['verify__binder']*6),b.SKILL,'explore')

    def test_nested_service_and_resume(self):
        import asyncio
        env,task = b.development(self.uid,self.prepared)
        original = env.act
        async def offline(text):
            return original(text)
        env.act = lambda text: asyncio.run(offline(text))
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)/self.uid
            ctx = b.make_context(b.MAG,self.uid,'estimate')
            sim = Offline([])
            t,_ = b.collect(folder,ctx,env,task,sim)
            n = sum(sim.calls.values())
            self.assertEqual(t['stop'],'delivered')
            b.collect(folder,ctx,env,task,sim)
            self.assertEqual(sum(sim.calls.values()),n)
            (folder/'trace.json').write_text('{}')
            with self.assertRaises(ValueError):
                b.collect(folder,ctx,env,task,sim)

    def test_upstream_fit_select_freeze(self):
        send=Fake()
        client=b.Client(b.make_context(b.SKILL,'Train80','learn'),send)
        book=learn.learn(samples(),client)
        self.assertIn('SkillDiscoveryOutput',send.schema)
        self.assertIn('SkillIdentificationOutput',send.schema)
        self.assertIn('refinement_rounds',book.learning_stats)
        self.assertEqual(book.num_skills,8)
        count = len(learn.candidates(book))
        self.assertIn(count,(2,3))
        entry=policy.catalog(book,['answer'])['answer']
        p=entry['profiles']['proposer']
        self.assertAlmostEqual(p['means']['answer.test.a'],8/9)
        self.assertAlmostEqual(p['usd'],.00001111,places=15)
        with tempfile.TemporaryDirectory() as tmp,patch.object(b,'OUT',Path(tmp)):
            book.learning_stats['fit']=self.fit
            book.save(b.OUT/'learn/book.json')
            b.data.save(b.OUT/'learn/calls.json',{})
            learn.seal(b.OUT/'learn')
            fake=Fake()
            winner=learn.select(self.prepared,fake)
            self.assertEqual(fake.n,count*40)
            self.assertEqual(winner.learning_stats['selected'],'full')
            self.assertEqual(self.execute(Fake(),b.SKILL,'select',book=winner)['stop'],'delivered')
            learn.select(self.prepared,fake)
            self.assertEqual(fake.n,count*40)
            (b.OUT/'select/book.json').write_text('{}')
            with self.assertRaises(ValueError):
                learn.load_book('select',self.prepared)


if __name__=='__main__':
    unittest.main()
