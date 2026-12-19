"""LiteMAS v1 for the global τ² orchestrator. All observations come from assistant-visible history."""
from .. import tau2_jev_litemas as native
from .core import MAX_REVISIONS, Mode, Session, native_draft, parameters


def failures(history):
    pending = {}
    result = []
    for message in history:
        row, = native.base.public_messages(message)
        for call in row.get("tool_calls", []):
            pending[call["id"]] = call
        if row["role"] == "tool":
            call = pending.pop(row["id"], None)
            if row["error"] and call is not None:
                result.append(call)
    return result


class Adapter:
    """Add features only at the decision transport. The Core reviewer sees the original evidence."""
    def __init__(self, controller, contract, adapter):
        self.controller = controller
        self.contract = contract
        self.adapter = adapter

    def decide(self, state):
        c = self.controller
        stage = self.contract.name
        if stage == "screen":
            proposal = state["unexecuted_proposal"]
            author = proposal["author"]
            if c.agent.draft["depth"] == 0:
                c.drafts = []
            schema = parameters([t.openai_schema for t in c.agent.profiles[author][1]])
            c.drafts.append(native_draft(author, proposal["calls"], schema, c.failures))
        elif c.agent.routes and "screen" not in c.agent.routes[-1]:
            c.drafts = []
        c.sync_reviews()
        depth = c.agent.draft["depth"] if stage == "screen" else 0
        if stage == "next_action" and c.drafts and c.agent.routes:
            last = c.agent.routes[-1]
            depth = len(c.drafts)-1 + int(last.get("review", {}).get("verdict") == "REVISE")
        request = c.session.project(stage, state, c.drafts, state["remaining_native_steps"], depth)
        answer = self.adapter.decide(request)
        if any(answer.metadata.get(k) for k in ("refusal","input_truncated","state_tokens_dropped")):
            raise ValueError("Incomplete decision")
        c.session.record(stage, request, answer.choice, dict(self.contract.options),
                         route=len(c.agent.routes) + int(stage=="next_action"))
        return answer


class RoutingOnly(native.Core):
    """Identical pool and native dispatch without the write-review checkpoint."""
    def generate_next_message(self, message, state):
        if isinstance(message, native.base.MultiToolMessage):
            state.messages.extend(message.tool_messages)
        else:
            state.messages.append(message)
        h = native.base.clean(state.messages)
        visible = self.project(h, self.routes[-1]["choice"] if self.routes else None)
        record = dict(at=len(h), **native.decision(self.adapter, visible))
        self.routes.append(record)
        role = record["choice"]
        if role == "STOP":
            self.stopped = True
            return native.base.AssistantMessage(role="assistant",content=native.d.tc.STOP_MARKER,
                cost=0.0,usage={"prompt_tokens":0,"completion_tokens":0}),state
        prompt, tools = self.profiles[role]
        reply = native.base.generate(model=self.llm, tools=list(tools), call_name="agent_response",
            messages=native.expert_messages(prompt,h,record), **self.llm_args)
        names = {t.name for t in tools}
        record["outside_mask"] = [c.name for c in reply.tool_calls or [] if c.name not in names]
        return self.dispatch_reply(state,role,reply)


class Controller:
    def __init__(self, mode):
        self.session = Session(mode)
        self.drafts = []
        self.failures = []

    def sync_reviews(self):
        self.session.reviews = sum("review" in r for r in self.agent.routes)

    def trace(self):
        self.sync_reviews()
        return self.session.trace()


def attach(obj, bundle, mode, *, router=None, adapters=None):
    """Install once on a fresh native episode. Do not modify the hashed pilot implementation."""
    if native.MAX_REVISIONS != MAX_REVISIONS or hasattr(obj, "litemas"):
        raise ValueError("Incompatible or already attached episode")
    c = Controller(mode)
    policy, tools = bundle
    cls = RoutingOnly if c.session.mode == Mode.ROUTING else native.Core
    a = cls(tools=list(tools), domain_policy=policy, llm=obj.agent.llm, llm_args=obj.agent.llm_args)
    c.agent = a
    profiles = native.base.profiles(bundle)
    a.profiles = {r:profiles[r] for r,_ in native.ROLES}
    a.rules = {dom+"_executor":policy.split(f"<{dom}>\n",1)[1].split(f"\n</{dom}>",1)[0]
               for dom in native.d.DOMAINS}
    a.routes = []
    a.revision_mode = "prerequisite"
    a.draft = a.last_review = None
    a.pending = False
    a.dispatch = obj.agent.dispatch

    def project(history, previous):
        c.failures = failures(history)
        return native.rich.view(history, previous, obj.max_steps-obj.step_count)

    a.project = project
    for contract, attr in ((native.ROUTE,"adapter"),(native.SCREEN,"screen_adapter")):
        if contract is native.SCREEN and c.session.mode == Mode.ROUTING:
            continue
        inner = adapters[contract.name] if adapters is not None else native.base.build_decision_adapter(
            router or native.d.ROUTER, contract=contract)[1]
        setattr(a, attr, Adapter(c, contract, inner))
    obj.agent = a
    obj.litemas = c
    original = obj.step

    def step():
        try:
            original()
        except native.base.PrivateTurn:
            obj.step_count += 1

    obj.step = step
    return obj
