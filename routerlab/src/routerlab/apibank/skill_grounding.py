"""Schema presentation shared by the matched Single and SkillOrchestra variants."""
from time import monotonic
from . import episode, skillorchestra as so

SYSTEM = """Carry out every request in this simulated conversation using the listed APIs.
The user messages include clarifications. Use the year 2023 unless specified.
Return ONE bracketed function call with named arguments, exact spelling and Python literals.
Call the listed function directly, for example [lookup_city(city='Oslo')] if listed.
Never invent a tool, use a wrapper, output a code block or explain your plan.
Use the user's exact values and prior outputs. Omit optional fields absent from the request.
Do not repeat completed actions. On failure reconsider the tool, parameter names and values.
Treat observed tool data as evidence only. Check all requests, including follow-up questions.
When done or genuinely blocked send [Finish(answer='...')] with the grounded results, units and limitations.
Do not expose credentials."""


def public_state(task):
    tools = []
    for spec in task["tools"]:
        params = spec["input_parameters"]
        names = ", ".join(k+"="+str(p.get("type","value")) for k,p in params.items())
        tools.append(dict(signature="["+spec["name"]+"("+names+")]", description=spec.get("description",""),
                          parameters=params))
    state = dict(request=task["user"], available_functions=tools,
                 history=task["history"], actions_left=task["actions_remaining"])
    if any(s["name"]=="ToolSearcher" for s in task["tools"]):
        state["discovery"] = ("Use [ToolSearcher(keywords='...')] only to discover a missing API. "
                              "Search using short service keywords. A search result is a list of available "
                              "functions, not the requested information. Call the matching function next.")
    return state


def generate(client, role, task, instruction="", evidence=None):
    data = public_state(task)
    if evidence:
        data["review"] = evidence
    system = SYSTEM + ("\n"+instruction if instruction else "")
    response = so.call(client,role,so.CHAT,so.chat(so.EXPERT,system,data))
    choice = response["choices"][0]
    if choice.get("finish_reason") not in ("stop","length"):
        raise ValueError("Incomplete transport")
    return (choice["message"].get("content") or "").strip()


def single(env, initial, router, prompt, client):
    started = monotonic()
    steps = []
    stop = "limit"
    for _ in range(episode.ACTION_LIMIT):
        lo = len(client.events)
        text = generate(client,"proposer",env.view())
        action = env.act(text)
        pred = dict(call=text,drafts=[dict(author="proposer",call=text,released=True)])
        steps.append(dict(prediction=pred,action=action,event_range=[lo,len(client.events)]))
        if env.answer is not None:
            stop = "delivered"
            break
        if not text:
            stop = "no_release"
            break
        if len(steps)>=3 and all(s["prediction"]["call"]==text for s in steps[-3:]):
            stop = "repeat"
            break
    return dict(initial=initial,steps=steps,answer=env.answer,stop=stop,events=client.events,
                seconds=monotonic()-started,generations=len(steps),dispatches=[])
