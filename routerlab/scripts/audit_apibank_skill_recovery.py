"""Post-run diagnostics only. Compare public retrieval, not counterfactual completion."""
from collections import Counter, defaultdict
import csv
from verify_apibank_single_matched import verify, ROOT, REPORT, load, digest, require, dev
from routerlab.apibank.validated import parse

RUN = ROOT/"runs/apibank/skillorchestra/recovery-dev100-s42"
DEST = REPORT/"trace_audit"
# Qualitative notes from inspecting all 21 tasks with missing coverage. Never read by the policy.
NOTES = {
    "T1-3463":"Date was normalized. The failed write also blocks the progress lookup.",
    "T1-3635":"Jev reused the first location. Nemotron missed the second request and denied it was asked.",
    "T1-3682":"Two field values were paraphrased. Both were rejected.",
    "T1-4181":"Both shortened the bed and view descriptions.",
    "T1-4481":"The supplied allergy category is consistent with the schema example but differs from the fixture.",
    "T1-5727":"Neither selected the exact category string. Category vocabulary is not fully specified.",
    "T2-6434":"No storage schema. Five blocked repeats in the same step per arm. Jev final syntax rejected.",
    "T2-7085":"Same router input after empty discovery. Jev finalized, Nemotron found doctor schema.",
    "T2-8119":"Older DM runs found the supplement API. Both new runs used entity then nutrition.",
    "T2-8377":"Same first worker payload, different search queries. Benefits API absent for Nemotron.",
    "T2-8737":"Same first worker payload, different first queries. Nemotron only obtained side effects.",
    "T3-1006":"Same failed input. Jev retried via Binder, Nemotron finalized.",
    "T3-1054":"User supplied New York City. Fixture requires New York.",
    "T3-1082":"User asked for provider only. Both supplied it. Fixture additionally queries price.",
    "T3-1115":"Both gave the observed scan price. Fixture additionally queries scan details.",
    "T3-1126":"Same worker input diverged on the third dispatch. Jev reached the review tool then over-executed.",
    "T3-1133":"Both listed or described providers. Fixture also requires details of the first provider.",
    "T3-1138":"08:00 versus 8:00 AM. No subsequent reminder identifier.",
    "T3-1154":"Both returned base price. Neither obtained the separate additional costs.",
    "T3-1165":"Both supplied the amount. Evidence for an explanation is incomplete.",
    "T3-1210":"Missing rating tool. A clinic query with an unsupported rating precedes the required lookup."
}


def write(filename, rows):
    with (DEST/filename).open("w",encoding="utf8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def first_difference(left, right):
    for a,b in zip(left["events"],right["events"]):
        same_input = a["payload"]==b["payload"]
        if a["kind"]==b["kind"]=="router":
            # Ignore only the checkpoint on decision requests.
            if any(a["payload"][k]!=b["payload"][k] for k in ("state","questions")):
                return "different_context"
            if a["response"]["answers"]["dispatch"]["choice"]!=b["response"]["answers"]["dispatch"]["choice"]:
                return "decision"
        elif same_input:
            if a["response"]["choices"][0]["message"]["content"]!=b["response"]["choices"][0]["message"]["content"]:
                return "worker"
        else:
            return "different_context"
    return "no_difference_in_common_prefix"


def analyze():
    verify()
    lock=load(REPORT/"comparison100/locked.json")
    tasks,banks,fixtures=dev.load()
    retrieval,misses,split=[],[],[]
    roles=defaultdict(Counter)
    for uid,t in sorted(tasks.items()):
        bank=banks.get(str(t["level"]),{})
        # This probe never reads reference calls to construct or choose a search query.
        alt={s["name"] for message in t["initial"]["user"] for s in dev.search(bank,message)} if t["level"]>1 else set()
        expected={q["name"] for q in fixtures[uid]["calls"]}
        results={}
        for key in ("jev","nemotron"):
            file=RUN/key/(uid+".json")
            require(digest(file.read_bytes())==lock["recovery_"+key+"/"+uid],uid+" changed")
            r=results[key]=load(file)
            done={s["action"]["name"] for s in r["steps"] if s["action"].get("output") is not None}
            missing=expected-done
            require(bool(missing)!=r["proxy"]["reference_covered"],uid+" coverage")
            visible={s["name"] for s in t["initial"]["tools"]}
            workers=[e for e in r["events"] if e["kind"]!="router"]
            require(len(workers)==len(r["dispatches"]),uid+" worker count")
            previous=None
            for e,d in zip(workers,r["dispatches"]):
                row=roles[key,d["mode"]+"__"+d["worker"]]
                row["chosen"]+=1
                text=e["response"]["choices"][0]["message"]["content"].strip()
                try:
                    name,_=parse(text)
                except ValueError:
                    name=None
                row["search_draft"]+=int(name=="ToolSearcher")
                if d["issue"]:
                    row["blocked"]+=1
                    row["repeat_blocked"]+=int(text==previous)
                    previous=text
                    continue
                previous=None
                act=r["steps"][d["action_index"]]["action"]
                require(name==act["name"],uid+" released action")
                if name=="ToolSearcher":
                    found=set(act["output"] or [])
                    row["new_schema"]+=int(bool(found-visible))
                    visible.update(found)
                elif name=="Finish":
                    row["finish"]+=1
                    row["finish_covered"]+=int(not missing)
                else:
                    row["other_api"]+=1
                    row["api_ok"]+=int(not act.get("exception"))
            if t["level"]>1:
                # A one-time trigger, evaluated only with public signals. Never alter the saved run.
                trigger=any(d["mode"]=="search" and d["worker"]=="binder" for d in r["dispatches"])
                trigger=trigger or any(s["action"].get("exception") for s in r["steps"])
                extra=len(t["initial"]["user"]) if trigger else 0
                retrieval.append(dict(task=uid,router=key,actual=int(expected<=visible),
                                      probe=int(expected<=alt),union=int(expected<=visible|alt),
                                      missing=" ".join(sorted(expected-visible)),
                                      extra_queries=len(t["initial"]["user"]),
                                      triggered=int(bool(trigger)),triggered_queries=extra,
                                      conditional_union=int(expected <= (visible|alt if trigger else visible)),
                                      actions_with_extra=len(r["steps"])+extra))
            if not missing:
                continue
            rejected={q["name"] for q in fixtures[uid]["calls"] if q["name"] in missing and not q["requires"]
                      and any(s["action"]["name"]==q["name"] and s["action"].get("exception")
                              and s["action"].get("arguments")!=q["arguments"] for s in r["steps"])}
            misses.append(dict(task=uid,router=key,missing=" ".join(sorted(missing)),
                               not_visible=" ".join(sorted(missing-visible)),
                               rejected_arguments=" ".join(sorted(rejected)),stop=r["stop"],note=NOTES[uid]))
        j,n=results.values()
        if j["proxy"]["reference_covered"]!=n["proxy"]["reference_covered"]:
            split.append(dict(task=uid,covered_by="jev" if j["proxy"]["reference_covered"] else "nemotron",
                              first_difference=first_difference(j,n)))
    require({r["task"] for r in misses}==set(NOTES),"review set changed")
    DEST.mkdir(exist_ok=True)
    fields="chosen blocked repeat_blocked search_draft new_schema finish finish_covered other_api api_ok".split()
    write("roles.csv",[dict(router=k,role=m,**{i:x[i] for i in fields}) for (k,m),x in sorted(roles.items())])
    write("retrieval.csv",retrieval)
    write("misses.csv",misses)
    write("differences.csv",split)
    for k in ("jev","nemotron"):
        print(k, {f:sum(r[f] for r in retrieval if r["router"]==k) for f in (
            "actual","probe","union","extra_queries","triggered","triggered_queries","conditional_union")})
    print(len(misses),"misses",Counter(x["first_difference"] for x in split))


if __name__=="__main__":
    analyze()
