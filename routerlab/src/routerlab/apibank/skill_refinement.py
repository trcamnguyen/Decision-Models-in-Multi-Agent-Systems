"""V3.1 for the local replay study. No access to the fixture, task id, or private catalog."""
import re
from time import monotonic
from routerlab.decision_models import DecisionContract
from . import skill_recovery_v3 as v
from .skill_recovery_v3 import base, shared, so, episode, etp30, parse

CHECK = """Review the proposed call BEFORE it is executed. Copy the user's complete noun phrases,
dates, times and category wording verbatim wherever the schema permits. Preserve numeric types.
Do not invent a year or translate free text into a code. Output the same function and fields with
grounded values, or the original call unchanged if it was already correct."""


def quote_finish(text):
    """Only re-encode a single malformed answer, never a tool call."""
    try:
        parse(text)
        return text
    except ValueError:
        m = re.fullmatch(r"""\[Finish\(answer=(['"])(.+)\1\)\]""", text, re.S)
        if not m or ")]" in m[2] or "[Finish(" in m[2]:
            return text
        return f"[Finish(answer={m[2]!r})]"


def review_fields(task, name, args):
    evidence = " ".join(task["user"] + [str(e["output"]) for e in task["history"]
                        if not e.get("exception") and e["name"]!="ToolSearcher"]).casefold()
    spec = next(t for t in task["tools"] if t["name"]==name)
    unsupported, short = [], []
    for k,x in args.items():
        if not isinstance(x,str) or not x.strip():
            continue
        desc = spec["input_parameters"][k].get("description","").casefold()
        if x.casefold() not in evidence and x.casefold() not in desc:
            unsupported.append(k)
        elif any(x.casefold()+" "+word in evidence for word in k.split("_") if len(word)>2):
            short.append(k)
    # A single noun next to its field name often is only grammatical context.
    return unsupported + (short if len(short)>1 else [])


def dependency(task):
    """A single failed lookup has acquired direct evidence for an argument."""
    history = task["history"]
    if not history:
        return None
    e = history[-1]
    if e.get("exception") or e["name"]=="ToolSearcher" or not isinstance(e["output"],dict):
        return None
    for old in reversed(history[:-1]):
        name = old["name"]
        if not old.get("exception") or not re.search(r"search|lookup|find|^get",name,re.I):
            continue
        if any(z["name"]==name and not z.get("exception") for z in history):
            continue
        if sum(z["name"]==name and z["arguments"]==old["arguments"] for z in history)!=1:
            continue
        if any(k in e["output"] and e["output"][k]==x and x is not None and x!=""
               for k,x in old["arguments"].items()):
            return name,old["arguments"]


def choose(client, router, task, prompt, dispatches, drafts, remaining, keys):
    if len(keys)==1:
        return keys[0]
    contract = DecisionContract("dispatch", base.GUIDE, tuple((k,base.DUTIES[k]) for k in keys))
    state = dict(task=shared.public_state(task), skill_handbook=prompt, cost_tradeoff=0.1,
                 previous_dispatches=list(dispatches), rejected_drafts=list(drafts),
                 remaining_generations=remaining)
    response = so.call(client,"router",*so.route_request(router,contract,state))
    mode,role,_ = so.interpret(router,contract,response)
    return mode+"__"+role


def run(env, initial, router, prompt, client):
    start = monotonic()
    steps, dispatches = [], []
    budget, stop = etp30.MULTI_LIMIT, "limit"
    probed = reviewed = False
    for _ in range(episode.ACTION_LIMIT):
        task = env.view()
        lo = len(client.events)
        drafts = []
        selected = pending = None
        failed = v.recovery_needed(task)
        recovering = failed or probed or reviewed
        automatic = False
        retry = dependency(task)
        while budget and len(drafts)<etp30.PER_ACTION:
            remaining = min(budget,etp30.PER_ACTION-len(drafts))
            probe = v.fallback(task) if not probed and budget>=2 else None
            # After an empty first lookup, a follow-up question can hide the first request.
            if (probed and not drafts and not retry and budget>=2 and len(task["user"])>1
                    and len(task["history"])==2 and all(e["name"]=="ToolSearcher" for e in task["history"])
                    and not task["history"][0].get("output")):
                probe = v.fallback(task)
                if probe:
                    selected,automatic = probe,True
                    break
            if failed and probe:
                automatic = probed = True
                selected = probe
                break
            keys = v.options(task,drafts,remaining)
            if pending or (retry and not drafts and "act__binder" in keys):
                keys = ["act__binder"]
            elif (failed and not reviewed and not drafts and "act__binder" in keys
                    and task["history"][-1]["name"]!="ToolSearcher"):
                reviewed = True
                keys = ["act__binder"]
            choice = choose(client,router,task,prompt,dispatches,drafts,remaining,keys)
            mode,role = choice.split("__")
            log = dict(worker=role,mode=mode,action_index=len(steps),forced=len(keys)==1)
            if choice=="search__binder" and probe:
                selected = probe
                automatic = probed = True
                dispatches.append(dict(log,issue=None,adapter=True))
                break
            checking = bool(pending)
            if checking:
                text = shared.generate(client,role,task,CHECK,drafts)
                fault = None
                log["review"] = "literal"
            elif retry and not drafts and choice=="act__binder":
                text = shared.generate(client,role,task,
                    "A previously failed lookup now has a confirmed input from the latest result. "
                    "Use that evidence to complete the lookup with the confirmed value.",drafts)
                fault = None
                log["review"] = "dependency"
            else:
                text,fault = v.worker(client,choice,task,drafts,recovering)
            budget -= 1
            if mode in ("answer","verify"):
                fixed = quote_finish(text)
                if fixed!=text:
                    log["quoted"] = True
                    text = fixed
            fault = fault or base.issue(text,task)
            if retry and fault=="This attempt already failed. Change the input or function." and parse(text)==retry:
                fault = None
            if mode=="answer" and not text.startswith("[Finish("):
                fault = "The answer role must submit Finish."
            elif not fault and text.startswith("[Finish(") and not drafts and mode not in ("answer","verify"):
                fault = "Review this proposed Finish against all requests before release."
            if checking:
                if not fault:
                    name,args = parse(text)
                    if name!=pending[0] or args.keys()!=pending[1].keys():
                        fault = "Review must preserve operation and fields."
                pending = None
            elif not fault and not drafts and remaining>=3 and mode=="act":
                name,args = parse(text)
                if name not in ("ToolSearcher","Finish") and not any(e["name"]==name for e in task["history"]):
                    fields = review_fields(task,name,args)
                    if fields:
                        pending = name,args
                        fault = "Check these values against the original wording before execution: "+", ".join(fields)
            drafts.append(dict(author=role,mode=mode,call=text,issue=fault,released=not fault))
            dispatches.append(dict(log,issue=fault))
            if not fault:
                selected = text
                break
        if selected is None:
            stop = "no_release"
            break
        action = env.act(selected)
        steps.append(dict(prediction=dict(call=selected,drafts=drafts,
                          termination="local_search" if automatic else "dispatch"),
                          action=action,event_range=[lo,len(client.events)]))
        if env.answer is not None:
            stop = "delivered"
            break
        if not budget:
            stop = "generation_limit"
            break
    return dict(initial=initial,steps=steps,dispatches=dispatches,events=client.events,stop=stop,
                answer=env.answer,seconds=monotonic()-start,generations=etp30.MULTI_LIMIT-budget)
