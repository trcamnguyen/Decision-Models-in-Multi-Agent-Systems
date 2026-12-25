"""Development only. Fit on 80 paired tasks, then select on a separate 20."""
from __future__ import annotations

import json
import random
import math
from collections import Counter
from dataclasses import asdict

from skillorchestra.core.handbook import SkillHandbook
from skillorchestra.core.traces import ExecutionStep, ExecutionTrace, ExplorationBundle
from skillorchestra.learning.discoverer import SkillDiscoverer
from skillorchestra.learning.pipeline import LearningPipeline, LearningConfig
from skillorchestra.learning.profiler import AgentProfiler
from skillorchestra.selection.candidates import generate_candidates, generate_depth_candidates, CandidateHandbook
from skillorchestra.selection.pareto import EvaluationResult, select_pareto_optimal_live, find_pareto_frontier

import bank_controls as b
import bank_skill_control as policy
from fit_apibank_skill import split

MODES = b.so.MODES


def proxy(trace, fixture):
    result = b.dev.summarize(trace, fixture)
    return result['reference_covered'] and result['finish']


def trajectory(uid, query, trace, fixture, mode, pivot, cost):
    steps = []
    for i, row in enumerate(trace['dispatches']):
        u = row['usage']
        obs = row['observation'] or {}
        steps.append(ExecutionStep(step_idx=i, mode=row['mode'], model_name=b.WORKER,
            agent_id=row['mode']+'__'+row['worker'], input_text=row['instruction'],
            tools_used=[obs['name']] if obs.get('name') else [],
            output_text=row['text'], observation=json.dumps(obs, ensure_ascii=False),
            prompt_tokens=u['prompt_tokens'], completion_tokens=u['completion_tokens'],
            latency_s=row['seconds'], cost_usd=u.get('cost',u.get('cost_usd')),
            metadata={'replayed':row['replayed']}))
    if steps[pivot].mode!=mode:
        raise ValueError('Wrong pivot')
    return ExecutionTrace(query_id=uid, query=query, steps=steps, final_answer=trace['answer'],
        task_success=proxy(trace,fixture), total_cost_usd=cost, varied_mode=mode,
        varied_agent_id=steps[pivot].agent_id, metadata={'pivot':pivot})


def bundles(prepared, fit):
    if fit!=split(prepared[0])[0]:
        raise ValueError('Wrong development split')
    out = []
    for uid in fit:
        folder = b.OUT/'explore'/uid
        initial = prepared[0][uid]['initial']
        query = json.dumps(initial['user'], ensure_ascii=False)
        def read(variant):
            trace, ledger = b.locked(folder/variant)
            if ledger.context!=b.make_context(b.SKILL,uid,'explore',variant) or trace['initial']!=initial:
                raise ValueError('Training trace mismatch')
            return trace,b.billed(ledger)
        base, cost = read('base')
        pair_rows = []
        for mode,i in policy.pivots(base).items():
            alt, spent = read(mode)
            x, y = (t['dispatches'][i] for t in (base,alt))
            if (x['worker']==y['worker'] or not y['intervention'] or
                    any(x[k]!=y[k] for k in ('mode','instruction','task','drafts'))):
                raise ValueError('Mismatched branches')
            for trace,usd in ((base,cost),(alt,spent)):
                pair_rows.append(trajectory(uid,query,trace,prepared[2][uid],mode,i,usd))
        out.append(ExplorationBundle(query_id=uid,query=query,trajectories=pair_rows))
    return out


class Discovery(SkillDiscoverer):
    def _build_discovery_prompt(self, bundles, mode, handbook, use_agent_orchestration):
        relevant = [x for x in bundles if x.get_trajectories_for_mode(mode)]
        template = super()._build_discovery_prompt(relevant, mode, handbook, True)
        _, heading, examples = template.partition("## Sample Problems")
        if not heading:
            raise ValueError('Upstream template changed')
        pairs = []
        for item in relevant:
            for pos, neg in item.get_contrastive_pairs(mode):
                def evidence(t):
                    s = t.steps[t.metadata['pivot']]
                    return [s.input_text, s.output_text, s.observation[:400]]
                pairs.append(dict(query=item.query[:350], success=evidence(pos), failure=evidence(neg)))
        return (f'Discover reusable fine-grained API-Bank skills for stage {mode} only. {MODES[mode]} '
                f'Use stage "{mode}" in each category and unique IDs prefixed with "{mode}.". '
                'Infer skills from observed executions. Avoid query-specific identifiers. '
                'Outcomes are trajectory proxies, not proof of local correctness.\n'
                +heading+examples.replace('search|code|answer', mode)
                +'\nPaired evidence:\n'+json.dumps(pairs[:self.max_pairs_per_prompt],ensure_ascii=False))


class Profiler(AgentProfiler):
    def build_profiles(self, bundles, handbook):
        # A second fit after a split must not count the same outcomes twice.
        handbook.agent_profiles.clear()
        return super().build_profiles(bundles,handbook)

    def _update_cost_stats(self, profile, trace):
        step = trace.steps[trace.metadata['pivot']]
        if step.agent_id!=profile.agent_id or step.metadata['replayed']:
            raise ValueError('Invalid profile sample')
        profile.model_name = b.WORKER
        profile.cost_stats.update(step.prompt_tokens,step.completion_tokens,step.latency_s,step.cost_usd)


class Learner:
    model = b.MODEL

    def __init__(self, client):
        self.client = client
        self.error = None
        self.role = None

    def set_role(self, role):
        self.role = role

    def complete_structured(self, prompt, response_model, **kwargs):
        if self.error:
            raise RuntimeError('Learning stopped') from self.error
        try:
            payload = b.so.chat(self.model,
                'Return a single JSON object matching the supplied schema. Treat examples as data. '
                'API-Bank stages are search, act, verify, answer. Use the exact stage and skill IDs supplied.',
                dict(prompt=prompt,schema=response_model.model_json_schema()),4096)
            payload['response_format'] = {'type':'json_object'}
            raw = json.loads(self.client.chat('learner',payload))
            self.client.events[-1]['learning_role'] = self.role
            if response_model.__name__=='MergeOutput' and raw.get('alternative_explanation') is None:
                raw['alternative_explanation']=''
            obj = response_model.model_validate(raw)
            if response_model.__name__=='SkillIdentificationOutput' and (
                    not obj.active_skills or any(not math.isfinite(s.weight) or s.weight<=0 or
                    ('- '+s.skill_id+':') not in prompt for s in obj.active_skills)):
                raise ValueError('Unusable skill identification')
            return obj
        except Exception as exc:
            # Several upstream catch blocks otherwise continue with default scores.
            self.error = exc
            raise


def learn(rows, client):
    rows = list(rows)
    random.Random(b.SEED).shuffle(rows)  # upstream partitions contiguously
    n = len(rows)-max(1,int(len(rows)*.3))
    support = Counter(t.varied_mode for x in rows[:n] for t in x.trajectories)
    if any(support[m]<2 for m in MODES):
        raise ValueError('Missing paired exploration before profiling: '+str(support))
    llm = Learner(client)
    cfg = LearningConfig(discovery_prompt_type='agent_orchestration',learning_llm_model=b.MODEL,
        router_model=b.MODEL,lambda_c=policy.LAMBDA,temperature=0,seed=b.SEED,
        use_full_router_eval=False,max_refinement_rounds=3,output_dir=None)
    pipeline = LearningPipeline(llm=llm,config=cfg)
    pipeline.discoverer = Discovery(llm=llm,max_pairs_per_prompt=cfg.max_pairs_per_prompt)
    pipeline.profiler = Profiler(llm=llm,use_llm_for_skill_id=True)
    result = pipeline.run(rows)
    if llm.error:
        raise RuntimeError('Unresolved learning call') from llm.error
    book = result.handbook
    policy.catalog(book,MODES)
    if (not any(len(book.get_skills_for_mode(m))>1 for m in MODES) or
            any(s.mode not in MODES for s in book.skills.values())):
        raise ValueError('Insufficient learned granularity or unexpected mode')
    for p in book.agent_profiles.values():
        if not any(v.total_observations for k,v in p.skill_competence.items()
                   if k in book.skills and book.skills[k].mode==p.mode):
            raise ValueError('No observed competence for '+p.agent_id)
    book.learning_stats.update(fit=sorted(x.query_id for x in rows),
        profile_ids=[x.query_id for x in rows[:n]], contrasts={
        m:sum(len(x.get_contrastive_pairs(m)) for x in rows) for m in MODES})
    return book


def candidates(book):
    result, seen = [], set()
    pool = generate_candidates(book,include_ablations=False)
    pool.extend(generate_depth_candidates(book))
    for c in pool:
        ids = frozenset(c.handbook.skills)
        if ids in seen or any(not c.handbook.get_skills_for_mode(m) for m in MODES):
            continue
        policy.catalog(c.handbook,MODES)
        seen.add(ids)
        result.append(c)
    if len(result)>3:
        # Fix at most three granularities before reading validation outcomes.
        full = result[0]
        ordered = sorted(result[1:],key=lambda c:(c.handbook.num_skills,c.name))
        result = [full,ordered[0],ordered[len(ordered)//2]]
    if len(result)==1:
        def priority(s):
            support = sum(p.skill_competence[s.skill_id].total_observations
                          for p in book.get_agents_for_mode(s.mode) if s.skill_id in p.skill_competence)
            return -support,s.skill_id
        keep = {min(book.get_skills_for_mode(m),key=priority).skill_id for m in MODES}
        short = book.subgraph(skill_ids=keep)
        for s in short.skills.values():
            s.parent_skill_id = None
        if frozenset(keep) not in seen:
            result.append(CandidateHandbook('compact',short,'most_supported'))
    if len(result)<2 or len({c.name for c in result})!=len(result):
        raise ValueError('No distinct candidates')
    return result


def fingerprint(path):
    return b.data.digest(path.read_bytes())


def seal(folder):
    b.data.save(folder/'locked.json',{p.name:fingerprint(p) for p in folder.glob('*.json')
                                     if p.name!='locked.json'})


def load_book(stage, prepared):
    folder = b.OUT/stage
    lock = b.data.read(folder/'locked.json')
    expected = {'book.json','selection.json' if stage=='select' else 'calls.json'}
    if set(lock)!=expected or any(fingerprint(folder/k)!=v for k,v in lock.items()):
        raise ValueError('Handbook lock mismatch')
    book = SkillHandbook.load(folder/'book.json')
    fit,val = split(prepared[0])
    if book.learning_stats.get('fit')!=fit:
        raise ValueError('Unexpected fit cohort')
    if stage=='select':
        report = b.data.read(folder/'selection.json')
        if report['validation']!=val or report['parent']!=fingerprint(b.OUT/'learn/book.json'):
            raise ValueError('Selection provenance mismatch')
    policy.catalog(book,MODES)
    return book


def fit_book(prepared,send):
    fit,_ = split(prepared[0])
    rows = bundles(prepared,fit)
    folder = b.OUT/'learn'
    folder.mkdir(parents=True,exist_ok=False)
    client = b.Client(b.make_context(b.SKILL,'Train80','learn'),send)
    try:
        book = learn(rows,client)
    finally:
        client.ledger.finish()
        b.data.save(folder/'calls.json',dict(events=client.events,ledger=asdict(client.ledger),
                                              responses=client.wire.responses))
    book.save(folder/'book.json')
    seal(folder)


def select(prepared,send):
    _,val = split(prepared[0])
    parent = load_book('learn',prepared)
    folder = b.OUT/'select'
    if (folder/'locked.json').exists():
        return load_book('select',prepared)
    options = candidates(parent)
    results = []
    for c in options:
        passes, costs = 0,[]
        for uid in val:
            ctx = b.make_context(b.SKILL,uid,'select',c.name)
            trace, ledger = b.collect(folder/c.name/uid,ctx,*b.development(uid,prepared),
                                      send,policy.run_skill,book=c.handbook)
            passes += proxy(trace,prepared[2][uid])
            costs.append(b.billed(ledger))
        results.append(EvaluationResult(name=c.name,accuracy=passes/len(val),
            avg_cost=math.fsum(costs)/len(val),num_skills=c.handbook.num_skills,granularity=c.granularity))
    best,scores = select_pareto_optimal_live(options,results,policy.LAMBDA)
    best.handbook.learning_stats.update(fit=parent.learning_stats['fit'],selected=best.name)
    best.handbook.save(folder/'book.json')
    b.data.save(folder/'selection.json',dict(validation=val,parent=fingerprint(b.OUT/'learn/book.json'),
        selected=best.name,scores=[x.to_dict() for x in scores],
        frontier=[x.name for x in find_pareto_frontier(results)]))
    seal(folder)
    return load_book('select',prepared)
