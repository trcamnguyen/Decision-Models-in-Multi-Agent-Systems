"""Read-only comparison of the two saved ToolSandbox runs and the pinned FRAMES router."""
from pathlib import Path
from collections import Counter
import json, hashlib, csv, math, subprocess, sys
from types import SimpleNamespace

BASE=Path(__file__).resolve().parents[1]
OLD=BASE/"runs/toolsandbox/native-systems/paired-s42"
NEW=BASE/"runs/litemas_v2_1/ts_controls_ds_v1"
OUT=BASE/"reports/controls_ds_v1"
UP=BASE.parent/".codex-tmp/SkillOrchestra"
REV="be0603bc29f4656a1c301c2a5d78dc6f1d7a5bd4"
sys.path.insert(0,str(UP))
from skillorchestra.adapters.stage_router import StageSkillHandbook, WeightedAverageStrategy, SkillWeight, SkillAnalysis
from skillorchestra.core.handbook import SkillHandbook
from skillorchestra.selection.candidates import generate_depth_candidates
import bank_skill_control as bank

def read(p):
    return json.loads(p.read_bytes())

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def locked(d,name):
    assert sha(d/name)==read(d/"locked.json")[name]
    return read(d/name)

def support(bundles):
    data={}
    for mode in ("act","search","answer","verify","clarify"):
        groups=[[t for t in b["trajectories"] if t["varied_mode"]==mode] for b in bundles]
        data[mode]=dict(tasks=sum(bool(g) for g in groups),
            multiple_workers=sum(len({t["varied_agent_id"] for t in g})>1 for g in groups),
            mixed=sum(len({t["task_success"] for t in g})>1 for g in groups))
    return data

def diffskills(book):
    result=[]
    for s in book.skills.values():
        profiles=book.get_agents_for_mode(s.mode)
        assert len(profiles)==2
        if len({p.skill_competence[s.skill_id].mean for p in profiles})>1:
            result.append(s.skill_id)
    return sorted(result)

def original_checks():
    model=WeightedAverageStrategy()
    result={}
    for name,weights in (("absent",None),("empty",[]),("zero",[SkillWeight("x",0)]),
                         ("unknown",[SkillWeight("unseen",100)])):
        analysis=None if weights is None else SkillAnalysis(stage="search",required_skills=weights)
        out=model.select_model("search",analysis,tool_call_model="search-2")
        result[name]=dict(alias=out.model_alias,logic=out.decision_logic,scores=out.all_scores)
    return result

def compare(c,book):
    # Re-run the real project selector. For the FRAMES score diagnostic, retain the
    # actual candidates; original aliases/cost tiers do not exist in ToolSandbox.
    mode=c["mode"]
    profiles={p.agent_id.split("__",1)[1]:p for p in book.get_agents_for_mode(mode)}
    skills={s.skill_id:s for s in book.get_skills_for_mode(mode)}
    stage=StageSkillHandbook()
    stage.skills[mode]=skills
    entry=dict(profiles={},skills=skills)
    for role in c["scores"]:
        p=profiles[role]
        entry["profiles"][role]=dict(means={k:p.skill_competence[k].mean for k in skills},
                                     usd=p.cost_stats.avg_cost_usd)
        stage.model_profiles[role]=SimpleNamespace(skill_scores={k:round(p.skill_competence[k].empirical_rate,4)
                                                              for k in skills})
    worker,_,scores=bank.choose(entry,c["weights"])
    assert worker==c["worker"]
    assert all(math.isclose(v,c["scores"][k][field],abs_tol=1e-10) for k,sc in scores.items() for field,v in sc.items())
    algo=WeightedAverageStrategy(stage)
    algo._get_models_for_stage=lambda _:list(scores)
    analysis=SkillAnalysis(mode,[SkillWeight(k,v*100) for k,v in c["weights"].items()])
    orig=algo.select_model(mode,analysis,tool_call_model=None).all_scores
    best=[k for k,v in orig.items() if max(orig.values())-v<.001]
    cheap=min(scores,key=lambda k:(scores[k]["usd"],k))
    return dict(compared=len(scores)>1,cheap=cheap==worker,
                tie=len({round(x["competence"],10) for x in scores.values()})==1,
                empirical_tie=len(best)>1,empirical_excludes_chosen=worker not in best)

def main():
    if not __debug__: raise RuntimeError("Assertions required")
    assert subprocess.check_output(["git","-C",str(UP),"rev-parse","HEAD"],text=True).strip()==REV
    assert not subprocess.check_output(["git","-C",str(UP),"status","--porcelain","--untracked-files=no"])
    ids=read(NEW/"protocol.json")["splits"]
    assert len(set().union(*ids.values()))==129
    meta=read(OLD/"skillorchestra/experiment_config.json")
    assert meta["handbook_sha256"]==sha(OLD/"selected_handbook.json")
    assert meta["config_sha256"]==sha(BASE/"configs/toolsandbox/native_systems.yaml")
    historical=read(OLD/"selected_handbook.json")
    stats=historical["metadata"]["learning_stats"]
    assert sorted(stats["toolsandbox_fit_ids"])==ids["train"]
    assert sorted(stats["toolsandbox_selection_ids"])==ids["validation"]
    legacy={t["task_id"]:t for t in map(json.loads,(OLD/"skillorchestra/public_trace.jsonl").read_text(encoding="utf-8-sig").splitlines())}
    assert sorted(legacy)==ids["test"]
    judgments=read(OLD/"official-baseline-metrics-audit.json")["skill-test"]
    assert sorted(judgments)==ids["test"]
    oldtrain=read(OLD/"skill-train/traces.json")
    assert sorted(b["query_id"] for b in oldtrain)==ids["train"]
    oldlimit={uid for uid,t in legacy.items() if any(sum("tool" in o for o in d["observations"])>7 for d in t["trajectory"])}
    result=dict(upstream=REV,probes=original_checks(),old=dict(
        skills=len(historical["skills"]),selection=read(OLD/"selected_handbook.selection.json"),
        modes=Counter(d["mode"] for t in legacy.values() for d in t["coordination"] if d["kind"]=="mode"),
        terminations=Counter(t["termination_reason"] for t in legacy.values()),
        invalid_mode_calls=sum(d["kind"]=="invalid_mode_call" for t in legacy.values() for d in t["coordination"]),
        over_limit=sorted(oldlimit),passes=sum(t["etp"] for t in judgments.values()),
        support=support(oldtrain)))
    bases=[]
    bundles=[]
    for i,uid in enumerate(ids["train"],1):
        folder=NEW/f"exp_{i:03d}"
        base=locked(folder,"base/trace.json")
        bundle=locked(folder,"bundle.json")
        assert base["task_id"]==bundle["query_id"]==uid
        bases.append(base)
        bundles.append(bundle)
    result["new_support"]=support(bundles)
    result["mode_used_before_pair_filter"]=Counter(m for b in bases for m in set(d["mode"] for d in b["trajectory"]))
    profiles=set(locked(NEW/"learn","book.json")["metadata"]["learning_stats"]["profile_ids"])
    for mode,stats in result["new_support"].items():
        stats["profile_tasks"]=sum(b["query_id"] in profiles and any(t["varied_mode"]==mode for t in b["trajectories"])
                                   for b in bundles)
    for mode,pool in (("act",["device_state_recovery_specialist","transactional_action_executor"]),
                      ("search",["personal_context_retriever","world_information_retriever"])):
        skipped=[b for b,row in zip(bases,bundles) if any(d["mode"]==mode for d in b["trajectory"])
                 and not any(t["varied_mode"]==mode for t in row["trajectories"])]
        assert all(sum(bool(b["available_tools"][w]) for w in pool)==1 for b in skipped)
        result["new_support"][mode]["single_worker_skipped"]=[b["task_id"] for b in skipped]
    full=SkillHandbook.load(NEW/"learn/book.json")
    opts=generate_depth_candidates(full)
    result["depth_options"]=len(opts)
    result["all_modes_nonempty"]=sum(all(o.handbook.get_skills_for_mode(m) for m in full.modes) for o in opts)
    result["runs"]={}
    with (OUT/"episodes.csv").open(encoding="utf-8-sig") as f:
        scores={x["task"]:int(x["candidate"]) for x in csv.DictReader(f) if x["method"]=="SkillOrchestra"}
    rows=[]
    validation=[]
    for key in ("val0","val1","val2","skill"):
        test=key=="skill"
        split="test" if test else "validation"
        path=NEW/("selected/book.json" if test else "candidates/"+key+".json")
        locked(path.parent,path.name)
        book=SkillHandbook.load(path)
        counts=Counter()
        terms=Counter()
        decisions=Counter()
        wins=[]
        values=[]
        workers=Counter()
        for i,uid in enumerate(ids[split],1):
            folder=NEW/f"{key}_{i:03d}"
            t=locked(folder,"trace.json")
            assert t["task_id"]==uid
            native=locked(folder,"evaluation.json")["metrics"]["similarity"]
            values.append(native)
            if not test:
                validation.append(dict(candidate=key,skills=book.num_skills,id=i,task=uid,similarity=native,
                    native_perfect=int(native==1),end=t["termination_reason"],final=int(t["finalization"]["response_emitted"]),
                    assistant_turns=sum(d["role"]=="assistant" for d in t["dialogue"]),
                    successful_tools="|".join(e["tool"] for e in t["tool_events"] if not e["error"])))
            if native==1: wins.append(uid)
            terms[t["termination_reason"]]+=1
            counts["final_emitted"]+=int(t["finalization"]["response_emitted"])
            flags=[]
            for j,c in enumerate(t["coordination"]):
                if c.get("kind")!="mode":continue
                workers[c["mode"]+"/"+c["worker"]]+=1
                if not c["scores"]:continue
                check=compare(c,book)
                if check["compared"]:
                    counts["two"]+=1
                    counts.update({k:int(v) for k,v in check.items() if k!="compared"})
                    decisions[c["mode"]]+=1
                else: counts["one"]+=1
                if j==len(t["coordination"])-1:
                    tools=set(t["available_tools"][c["worker"]])
                    other={name for w in c["scores"] if w!=c["worker"] for name in t["available_tools"][w]}
                    flags=sorted(k for k in other-tools if k in c["instruction"])
            if test:
                rows.append(dict(id=i,task=uid,old_etp=int(judgments[uid]["etp"]),old_over7=int(uid in oldlimit),
                        old_end=legacy[uid]["termination_reason"],new_etp=scores[uid],new_end=t["termination_reason"],
                        final_mode=t["coordination"][-1].get("mode",""),final_worker=t["coordination"][-1].get("worker",""),
                        explicit_tool_only_on_other_worker="|".join(flags)))
        result["runs"][key]=dict(skills=book.num_skills,differentiating=diffskills(book),terms=terms,counts=counts,
                                 workers=workers,decisions=decisions,native_perfect=wins,similarity=math.fsum(values)/len(values))
    with (OUT/"skill_validation.csv").open("w",encoding="utf-8-sig",newline="") as dest:
        w=csv.DictWriter(dest,fieldnames=list(validation[0]));w.writeheader();w.writerows(validation)
    result["repeat_named_mismatch"]=[row["id"] for row in rows if row["new_end"]=="repeat" and row["explicit_tool_only_on_other_worker"]]
    result["paired_outcomes"]={end:dict(n=len(sub),old=sum(x["old_etp"] for x in sub),new=sum(x["new_etp"] for x in sub))
        for end in sorted({row["new_end"] for row in rows}) for sub in [[row for row in rows if row["new_end"]==end]]}
    with (OUT/"skill_transfer.csv").open("w",encoding="utf-8-sig",newline="") as dest:
        w=csv.DictWriter(dest,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    (OUT/"skill_audit.json").write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print(result["runs"]["skill"]["counts"],result["repeat_named_mismatch"],result["paired_outcomes"])

if __name__=="__main__":
    main()
