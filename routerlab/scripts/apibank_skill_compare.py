"""Train-100 replay. Separate immutable runs for Single-30 and SkillOrchestra variants."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from time import monotonic
from unittest.mock import patch
import os

import run_apibank_skill_dev100 as batch
from run_apibank_skill_dev100 import (OUT, ROOT, BOOK, dev, so, read, save, digest, episode,
                                       handbook, load_dotenv, TLS, PairedClient, ROUTERS)

def single(env, initial, router, prompt, client):
    """Use the Single-30 message, limits and repeat stop of the frozen API-Bank runner."""
    class Worker:
        def generate(self, role, ignored, state):
            body = so.chat(so.EXPERT, episode.RULES+" "+episode.ROLES[role]+episode.FORMAT, state)
            choice=so.call(client,role,so.CHAT,body)["choices"][0]
            # Match Backend.generate: a length-limited response goes to the
            # ordinary action parser and consumes its generation, without retry.
            if choice.get("finish_reason") not in ("stop","length"):
                raise ValueError("Incomplete transport")
            return choice["message"].get("content") or ""
    start = monotonic()
    steps = []
    stop = "limit"
    for _ in range(episode.ACTION_LIMIT):
        lo = len(client.events)
        pred = episode.wf.predict(env.view(), Worker(), "single", 6)
        action = env.act(pred["call"])
        steps.append(dict(prediction=pred, action=action, event_range=[lo,len(client.events)]))
        if env.answer is not None:
            stop = "delivered"
            break
        if not pred["call"]:
            stop = "no_release"
            break
        if len(steps)>=3 and all(s["prediction"]["call"]==pred["call"] for s in steps[-3:]):
            stop = "repeat"
            break
    return dict(initial=initial,steps=steps,answer=env.answer,stop=stop,events=client.events,
                seconds=monotonic()-start,generations=len(steps),dispatches=[])


def policy(name):
    if name=="single30":
        return single, ["single"], 30, []
    from routerlab.apibank import skill_grounding
    if name=="matched":
        return skill_grounding.single, ["single"], 30, [skill_grounding.__file__]
    from routerlab.apibank import skill_recovery
    return skill_recovery.run, list(ROUTERS), 10, [skill_grounding.__file__, skill_recovery.__file__]


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("variant",choices=["single30","matched","recovery"])
    cli.add_argument("--execute", action="store_true")
    cli.add_argument("--jobs",type=int,default=12)
    cli.add_argument("--stop-usd",type=float,required=True)
    args=cli.parse_args()
    if not 1<=args.jobs<=16 or not 0<args.stop_usd<=1:
        cli.error("Invalid limit or concurrency")
    run, routers, actions, extra=policy(args.variant)
    folder=OUT/(args.variant+"-dev100-s42")
    book=handbook()
    tasks,banks,fixtures=dev.load()
    original=read(batch.RUN/"protocol.json")
    ids=original["ids"]
    if (len(ids)!=100 or set(ids)!=set(tasks) or original["inputs"]!=episode.fingerprint(tasks)
            or original["handbook"]!=digest(BOOK.read_bytes())):
        raise ValueError("Dev-100 input or handbook drift")
    files=[__file__,batch.__file__,episode.__file__,episode.wf.__file__,dev.__file__,so.__file__,*extra]
    protocol=dict(ids=ids,variant=args.variant,actions=actions,routers=routers,worker=so.EXPERT,
                  inputs=original["inputs"],handbook=original["handbook"] if routers!=["single"] else None,
                  sources={p.name:digest(p.read_bytes()) for p in map(Path,files)})
    if (folder/"protocol.json").exists() and read(folder/"protocol.json")!=protocol:
        raise ValueError("Protocol changed")
    todo=[(uid,r) for i,uid in enumerate(ids) for r in routers[::(-1 if i%2 else 1)]
          if not (folder/r/(uid+".json")).exists()]
    print(args.variant,len(todo),"pending")
    if not todo or not args.execute:
        return
    for root in (ROOT,ROOT.parent):
        load_dotenv(root/".env")
    if not os.getenv("OPENROUTER_API_KEY"):
        raise ValueError("Missing API key")
    save(folder/"protocol.json",protocol)
    with patch.object(batch,"RUN",folder):
        meter=batch.Batch(args.stop_usd)

    def one(uid,router):
        if meter.stop.is_set():
            return False
        TLS.slot=router+"/"+uid
        task=tasks[uid]
        env=dev.Replay(task,banks.get(str(task["level"]),{}),fixtures[uid])
        journal=folder/"journal"/router/uid
        resumed=journal.exists()
        client=PairedClient(meter,journal)
        result=run(env,task["initial"],router,book["prompt"] if routers!=["single"] else None,client)
        if len(client.events)!=len(list(journal.glob("*.json"))):
            raise RuntimeError("Unused prefix")
        result.update(episode=uid,mode=router,split="dev100",etp=None,prefix_replayed=resumed,
                      usd=sum(e["usd"] for e in client.events),proxy=dev.summarize(result,fixtures[uid]))
        save(folder/router/(uid+".json"),result)
        return True

    completed=len(routers)*100-len(todo)
    errors=0
    with patch.object(episode,"ACTION_LIMIT",actions), ThreadPoolExecutor(max_workers=args.jobs) as pool:
        futures={pool.submit(one,*pair):pair for pair in todo}
        for f in as_completed(futures):
            try:
                if f.result():
                    completed+=1
                    if completed%10==0:
                        print(completed,round(meter.state["usd"],6))
            except Exception as exc:
                errors+=1
                print("Unscored",futures[f],type(exc).__name__,str(exc)[:120])
                if errors>=4 or isinstance(exc,batch.requests.RequestException):
                    meter.stop.set()
    print("Completed",completed,"USD",meter.state["usd"])
    if completed!=100*len(routers):
        raise SystemExit(2)

if __name__=="__main__":
    main()
