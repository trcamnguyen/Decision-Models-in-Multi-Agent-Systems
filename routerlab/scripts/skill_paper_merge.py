"""Replay discovery, profiling and merge records with atomic replacement of source IDs."""
from collections import defaultdict
from copy import deepcopy
import json,re
from skillorchestra.core.types import BetaCompetence,Skill,SkillProvenance
from skillorchestra.core.handbook import SkillHandbook
from skill_paper_etp import read,OLD,sha

def replace_pair(mapping,a,b,key,value):
    if a==b or a not in mapping or b not in mapping or (key in mapping and key not in {a,b}):
        raise ValueError("Invalid merge sources or destructive third-key overwrite")
    del mapping[a],mapping[b]
    mapping[key]=value

def restore(directory):
    for key,h in read(directory/"locked.json").items():
        assert sha(directory/key)==h
    book=SkillHandbook.load(directory/"book.json")
    events=read(directory/"calls.json")["events"]
    registry={}
    cells=defaultdict(dict)
    seen=[]
    collisions=[]
    merges=0
    for e in events:
        role=e["learning_role"]
        if role not in ("skill_discoverer","skill_identifier","skill_refiner"):continue
        raw=json.loads(e["response"]["choices"][0]["message"]["content"])
        prompt=json.loads(e["payload"]["messages"][-1]["content"])["prompt"]
        if role=="skill_discoverer":
            for cat in raw["categories"]:
                for s in cat["skills"]:
                    sid=s["id"]
                    registry.setdefault(sid,cat["stage"])
                    for profile in book.get_agents_for_mode(cat["stage"]):
                        cells[profile.agent_id].setdefault(sid,BetaCompetence())
        elif role=="skill_identifier":
            mode=prompt.split("## Operational Mode\n")[1].splitlines()[0]
            pairs=re.findall(r"^- ([a-z_]+) \[(CORRECT|WRONG)\]:",prompt,re.M)
            assert len(pairs)==2 and all(book.agent_profiles[k].mode==mode for k,_ in pairs)
            seen.append((mode,pairs))
            for sid in {s["skill_id"] for s in raw["active_skills"]}:
                assert registry[sid]==mode
                for agent,outcome in pairs:
                    bc=cells[agent][sid]
                    if outcome=="CORRECT":bc.alpha+=1
                    else:bc.beta+=1
        elif raw.get("should_merge") and raw.get("merged_skill"):
            a,b=re.findall(r"^### Skill [12]: (.+)$",prompt,re.M)
            info=raw["merged_skill"]
            key=info["skill_id"]
            mode=registry[a]
            assert mode==registry[b]
            merges+=1
            replace_pair(registry,a,b,key,mode)
            for profile in book.get_agents_for_mode(mode):
                table=cells[profile.agent_id]
                combined=BetaCompetence(alpha=(table[a].alpha+table[b].alpha)/2,
                                        beta=(table[a].beta+table[b].beta)/2)
                replace_pair(table,a,b,key,combined)
            if key in (a,b):
                collisions.append(dict(sources=[a,b],key=key,name=info["name"],
                     description=info["description"],indicators=info["indicators"],rationale=raw["rationale"]))
    expected=[]
    tasks=read(OLD/"protocol.json")["splits"]["train"]
    for uid in book.learning_stats["profile_ids"]:
        d=OLD/f"exp_{tasks.index(uid)+1:03d}"
        assert sha(d/"bundle.json")==read(d/"locked.json")["bundle.json"]
        traces=read(d/"bundle.json")["trajectories"]
        for mode in dict.fromkeys(t["varied_mode"] for t in traces):
            expected.append((mode,[(t["varied_agent_id"],"CORRECT" if t["task_success"] else "WRONG")
                for t in traces if t["varied_mode"]==mode]))
    assert seen==expected
    assert merges==sum(round_["merges_applied"] for round_ in book.learning_stats["refinement_rounds"])
    assert set(registry)-set(book.skills)=={c["key"] for c in collisions}
    assert not set(book.skills)-set(registry)
    checked=0
    for agent,p in book.agent_profiles.items():
        for k,v in p.skill_competence.items():
            assert (v.alpha,v.beta)==(cells[agent][k].alpha,cells[agent][k].beta),(agent,k)
            checked+=1
    for info in collisions:
        key=info["key"]
        mode=registry[key]
        prov=SkillProvenance(refinement_history=[dict(action="merge",sources=info["sources"],
            rationale=info["rationale"])])
        book.add_skill(Skill(skill_id=key,name=info["name"],description=info["description"],
                              indicators=info["indicators"],mode=mode,provenance=prov))
        for profile in book.get_agents_for_mode(mode):
            profile.skill_competence[key]=deepcopy(cells[profile.agent_id][key])
    assert set(book.skills)==set(registry)
    audit=dict(input=sha(directory/"book.json"),collisions=collisions,verified_cells=checked,
               merges=merges,identifications=len(seen),size=len(book.skills))
    book.learning_stats["merge_replay"]=audit
    return book,audit
