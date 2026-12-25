"""Offline Train-100 comparison and replay with the two Binder checks disabled."""
import csv
from math import comb
from unittest.mock import patch
from apibank_skill_trial import trial, REPORT, OUT, OLD, RUN, ROUTERS, read, save, digest, dev, handbook, episode
from routerlab.apibank import skill_refinement as ref

DEST = REPORT/"trial100"
REFINED = OUT/"v31-dev100-s42"


class ReplayPrefix:
    """Require an unbroken matching request/response prefix from one recorded run."""
    def __init__(self, parents):
        self.events=[]
        self.parents=parents

    def request(self, kind, url, payload):
        n=len(self.events)
        key=episode.fingerprint([kind,url,payload])
        candidates={name:x for name,x in self.parents.items() if n<len(x) and x[n]["key"]==key
                    and x[n]["kind"]==kind and x[n]["payload"]==payload}
        if not candidates:
            raise ValueError("Unobserved branch, cannot infer result offline")
        event=next(iter(candidates.values()))[n]
        self.parents={name:x for name,x in candidates.items() if x[n]==event}
        self.events.append(event)
        return event["response"]


def reduced(task,bank,fixture,r,book,parents):
    client=ReplayPrefix({k:parents[k]["events"] for k in ("v3","v31")})
    env=dev.Replay(task,bank,fixture)
    # Sequential offline evaluation only. Switch off the two additional Binder passes.
    with patch.object(ref,"review_fields",lambda *_:[]), patch.object(ref,"dependency",lambda _:None):
        result=ref.run(env,task["initial"],r,book["prompt"],client)
    assert result["generations"]==sum(e["kind"]!="router" for e in client.events)<=30
    assert len(result["steps"])<=10 and all(len(s["prediction"]["drafts"])<=6 for s in result["steps"])
    result.update(proxy=dev.summarize(result,fixture),usd=sum(e["usd"] for e in client.events),
                  prefix=next(iter(client.parents)))
    assert result["proxy"]["reference_covered"]==(len(env.done)==len(env.calls))
    return result


def cov(x):
    return int(x["proxy"]["reference_covered"])


def rows():
    tasks,banks,fixtures=dev.load()
    book=handbook()
    hashes={}
    for uid,t in sorted(tasks.items()):
        single=read(OUT/"matched-dev100-s42/single"/(uid+".json"))
        for r in ROUTERS:
            arms={}
            for name,folder in (("v2",OLD),("v3",RUN),("v31",REFINED)):
                path=folder/r/(uid+".json")
                hashes[f"{name}/{r}/{uid}"]=digest(path.read_bytes())
                arms[name]=read(path)
            arms["lean"]=reduced(t,banks.get(str(t["level"]),{}),fixtures[uid],r,book,arms)
            for name,x in arms.items():
                decisions=x["dispatches"]
                yield dict(task=uid,router=r,arm=name,level=t["level"],outside=int(uid not in book["fit"]),
                    single=cov(single),original=cov(arms["v2"]),coverage=cov(x),
                    finish=int(bool(x["answer"])),both=int(bool(x["answer"]))*cov(x),
                    blocked=sum(bool(d["issue"]) for d in decisions),
                    fallback=sum(s["prediction"]["termination"]=="local_search" for s in x["steps"]),
                    quoted=sum(bool(d.get("quoted")) for d in decisions),
                    review=sum(bool(d.get("review")) for d in decisions),
                    actions=len(x["steps"]),generations=x["generations"],requests=len(x["events"]),
                    usd=x["usd"],additional=x.get("paid",0),prefix=x.get("prefix",""),
                    replay_digest=episode.fingerprint([x["steps"],x["dispatches"],x["answer"]]))
    lock=DEST/"traces.json"
    if lock.exists() and read(lock)!=hashes:
        raise ValueError("Trace drift")
    save(lock,hashes)


def write(name,data):
    with (DEST/name).open("w",encoding="utf8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(data[0]))
        w.writeheader()
        w.writerows(data)


def main():
    trial(False,6,.04,True)
    DEST.mkdir(exist_ok=True,parents=True)
    data=list(rows())
    assert len(data)==800
    summary=[]
    for router in ROUTERS:
        for arm in ("v2","v3","v31","lean"):
            group=[x for x in data if x["router"]==router and x["arm"]==arm]
            total=dict(router=router,arm=arm)
            for k in ("coverage","finish","both","actions","blocked","fallback","quoted","review",
                      "generations","requests","usd","additional"):
                total[k]=sum(x[k] for x in group)
            total["outside"]=sum(x["coverage"]*x["outside"] for x in group)
            for level in (1,2,3):
                total[f"L{level}"]=sum(x["coverage"] for x in group if x["level"]==level)
            for k in ("single","original"):
                a,b=[sum(x["coverage"]-x[k]==s for x in group) for s in (1,-1)]
                total[k+"_win"]=a
                total[k+"_loss"]=b
                total[k+"_p"]=min(1,2*sum(comb(a+b,i) for i in range(min(a,b)+1))/2**(a+b))
            summary.append(total)
    write("paired.csv",data)
    write("summary.csv",summary)


if __name__=="__main__":
    main()
