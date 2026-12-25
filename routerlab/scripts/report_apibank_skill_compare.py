"""Rebuild matched API-Bank Train-100 tables entirely offline from saved model responses."""
from collections import Counter, deque
from math import isclose, comb
from pathlib import Path
from unittest.mock import patch
import csv

from apibank_skill_compare import policy, OUT, ROOT, batch, dev, so, episode, read, save, digest, handbook

REPORT = ROOT/"reports/apibank_skillorchestra/comparison100"


class Offline:
    def __init__(self, events):
        self.events = []
        self.queue = deque(events)

    def request(self, kind, url, payload):
        e=self.queue.popleft()
        assert (kind, payload)==(e["kind"],e["payload"])
        assert episode.fingerprint([kind,url,payload])==e["key"]
        self.events.append(e)
        return e["response"]


def prepare():
    tasks,banks,fixtures=dev.load()
    book=handbook()
    ids=set(tasks)
    results=[]
    locks={}
    requests=set()
    for variant in ("single30","matched","dm","recovery"):
        folder=OUT/(variant+"-dev100-s42")
        protocol=read(folder/"protocol.json")
        meter=read(folder/"meter.json")
        assert not meter["pending"]
        assert set(protocol["ids"])==ids and protocol["inputs"]==episode.fingerprint(tasks)
        if variant=="dm":
            run,routers,actions=so.run,batch.ROUTERS,10
        else:
            run,routers,actions,_=policy(variant)
        total=0
        n=0
        for router in routers:
            label=variant if router=="single" else variant+"_"+router
            assert {p.stem for p in (folder/router).glob("*.json")}==ids
            for uid,t in sorted(tasks.items()):
                path=folder/router/(uid+".json")
                r=read(path)
                assert (uid,t["initial"],router)==(r["episode"],r["initial"],r["mode"])
                locks[label+"/"+uid]=digest(path.read_bytes())
                env=dev.Replay(t,banks.get(str(t["level"]),{}),fixtures[uid])
                client=Offline(r["events"])
                with patch.object(episode,"ACTION_LIMIT",actions):
                    x=run(env,t["initial"],router,book["prompt"] if router!="single" else None,client)
                assert not client.queue
                for field in ("answer","steps","stop","dispatches","generations"):
                    assert r[field]==x[field],(label,uid,field)
                assert len(r["steps"])<=actions and r["generations"]<=30
                assert all(len(s["prediction"]["drafts"])<=6 for s in r["steps"])
                assert r["proxy"]==dev.summarize(x,fixtures[uid])
                assert r["proxy"]["reference_covered"]==(len(env.done)==len(env.calls))
                assert bool(r["answer"])==r["proxy"]["finish"]
                cost=sum(e["usd"] for e in client.events)
                assert isclose(cost,r["usd"])
                for event in client.events:
                    rid=event["response"]["id"]
                    assert rid and rid not in requests
                    requests.add(rid)
                    n+=1
                total+=cost
                ok=int(r["proxy"]["reference_covered"])
                gen=[e for e in client.events if e["kind"]!="router"]
                assert len(gen)==r["generations"]
                roles=Counter(e["kind"] for e in gen)
                results.append(dict(method=label,uid=uid,level=t["level"],
                    subset="fit80" if uid in book["fit"] else "val20",
                    coverage=ok,finish=int(bool(r["answer"])),both=ok*int(bool(r["answer"])),
                    stop=r["stop"],repeat=int(r["stop"]=="repeat"),generations=len(gen),
                    proposer=roles["proposer"],binder=roles["binder"],verifier=roles["verifier"],
                    proposals_rejected=sum(bool(d.get("issue")) for d in r["dispatches"]),
                    decisions=len(client.events)-len(gen),replayed=r["prefix_replayed"],
                    router_usd=sum(e["usd"] for e in client.events if e["kind"]=="router"),usd=cost))
        assert n==meter["requests"] and isclose(total,meter["usd"],abs_tol=1e-9)
        print(variant,n,"requests",round(total,7),flush=True)
    return results,locks


def table(name,rows):
    with (REPORT/name).open("w",encoding="utf8",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def paired(rows):
    arms={r["method"] for r in rows}
    by={k:{r["uid"]:r for r in rows if r["method"]==k} for k in arms}
    for router in batch.ROUTERS:
        method="recovery_"+router
        for baseline in ("single30","matched","dm_"+router):
            for metric in ("coverage","both"):
                diffs=Counter(by[method][uid][metric]-r[metric] for uid,r in by[baseline].items())
                a,b=diffs[1],diffs[-1]
                p=min(1,2*sum(comb(a+b,i) for i in range(min(a,b)+1))/2**(a+b))
                yield dict(method=method,baseline=baseline,metric=metric,wins=a,losses=b,
                           equal=diffs[0],p_exact_exploratory=p)


def main():
    if not __debug__:
        raise RuntimeError("Enable assertions")
    from verify_apibank_single_matched import verify
    verify()
    rows,locks=prepare()
    REPORT.mkdir(exist_ok=True,parents=True)
    lock=REPORT/"locked.json"
    assert not lock.exists() or read(lock)==locks
    save(lock,locks)
    table("episodes.csv",rows)
    table("paired.csv",list(paired(rows)))
    summary=[]
    for group in ("all100","fit80","val20","L1","L2","L3"):
        for name in dict.fromkeys(r["method"] for r in rows):
            arm=[r for r in rows if r["method"]==name and group in ("all100",r["subset"],"L"+str(r["level"]))]
            totals={k:sum(r[k] for r in arm) for k in ("coverage","finish","both","repeat","generations",
                "proposer","binder","verifier","proposals_rejected","decisions","router_usd","usd")}
            summary.append(dict(group=group,method=name,n=len(arm),**totals))
            if group in ("all100","val20"):
                print(name,len(arm),totals["coverage"],totals["finish"],totals["both"],round(totals["usd"],6))
    table("summary.csv",summary)


if __name__=="__main__":
    main()
