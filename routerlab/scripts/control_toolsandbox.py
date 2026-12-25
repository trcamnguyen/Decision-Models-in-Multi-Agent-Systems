"""ToolSandbox controls matched to API-Bank controls_ds_v1. No live sender here."""
from contextlib import nullcontext
import time
from functools import lru_cache
import bank_controls as bank
from audit_sandbox_v2 import splits
from routerlab.litemas_v2 import systems, SPEC, ROOT
from routerlab.litemas_v2.maps import data3
from routerlab.litemas_v2.metrics import Ledger
from routerlab.litemas_v2.transport import SandboxChat, Wire, CHAT
from routerlab.toolsandbox import native_bridge as bridge, native_magentic, native_skills
from routerlab.ts_user_turn import Conversation

RUN = "ts_controls_ds_v1"
MAG, SKILL = bank.MAG, bank.SKILL
MODEL, WORKER = bank.MODEL, bank.WORKER
CAP = {MAG:bank.CONFIG["magentic_tokens"], SKILL:bank.CONFIG["skill_tokens"]}
SPLIT = {"explore":"train", "select":"validation", "main":"test"}


def config():
    cfg = systems.native_config()
    # The YAML aliases user and worker. Replace whole entries to keep the simulator unchanged.
    for kind, model in (("orchestrator",MODEL),("worker",WORKER)):
        old = cfg["models"][kind]
        cfg["models"][kind] = dict(checkpoint=model, base_url=old["base_url"],
            api_key_env=old["api_key_env"], temperature=0, extra_body={"reasoning":{"enabled":False}})
    return cfg


@lru_cache(maxsize=1)
def check():
    bank.check()
    cfg = config()
    if (SPEC["expert"]!=WORKER or SPEC["reviewer"]!=MODEL or cfg["seed"]!=bank.SEED or
            cfg["budget"]!=dict(dispatches=12,tool_calls=16,user_turns=4,wall_seconds=600)
            or SPEC["toolsandbox"]["batch"]!=7):
        raise ValueError("Control settings changed")
    saved=bank.data.read(bank.OUT/"magentic_protocol.json")
    if saved["config"]!=bank.CONFIG or saved["files"]["scripts/bank_controls.py"]!=bank.data.digest(
            (ROOT/"scripts/bank_controls.py").read_bytes()):
        raise ValueError("API-Bank runtime differs from its recorded experiment")
    return cfg


def context(method,uid,phase="main",variant="default"):
    if method not in CAP or phase not in SPLIT or uid not in splits()[SPLIT[phase]]:
        raise ValueError("Unexpected method, phase or split")
    if method==MAG and phase!="main":
        raise ValueError("Magentic-One has no handbook")
    return dict(run=RUN,benchmark="toolsandbox",split=SPLIT[phase],task=uid,phase=phase,
                seed=bank.SEED,method=method,router="",orchestrator=MODEL,variant=variant)


class ControlWire(Wire):
    """Use the same model checks, retry accounting and provider policy as bank.Client."""
    def __call__(self,url,body,headers,timeout,*,role,deadline=None):
        worker=role=="worker"
        if role not in ("worker","user","orchestrator","learner") or url!=CHAT:
            raise ValueError("Unexpected control origin")
        model=WORKER if worker or role=="user" else MODEL
        limit={"worker":bank.CONFIG["worker_tokens"],"user":512,"learner":4096,
               "orchestrator":CAP[self.ledger.context["method"]]}[role]
        if body.get("model")!=model or body.get("temperature")!=0 or body.get("max_tokens")!=limit or (
                body.get("reasoning")!={"enabled":False}):
            raise ValueError("Control request drift")
        body=dict(body)
        if worker:
            body.update(provider=dict(only=["primeintellect/flex"],allow_fallbacks=False,
                        max_price=dict(prompt=.05,completion=.07)),service_tier="flex")
        elif role!="user":
            body.update(provider=dict(sort="price",max_price=dict(prompt=.06,completion=.40)))
        start=len(self.ledger.attempts)
        try:
            # 'review' is only the frozen transport's DeepSeek channel, never a review.
            raw=super().__call__(url,body,headers,timeout,role="expert" if model==WORKER else "review",
                                 deadline=deadline)
            if worker and (raw.get("provider")!="PrimeIntellect" or raw.get("service_tier","flex")!="flex"):
                self.ledger.failed=True
                raise ValueError("Unexpected worker provider")
            return raw
        finally:
            for row in self.ledger.attempts[start:]:
                row.update(role="expert" if worker else "simulator" if role=="user" else role,actor=role)


class Episode(systems.CappedEpisode):
    def __init__(self,ctx,scenarios,wire):
        cfg=config()
        clients={key:SandboxChat(value,key,wire) for key,value in cfg["models"].items()}
        super().__init__(ctx["task"],scenarios,cfg,clients)
        self.ctx=ctx
        self.wire=wire
        self.mode=None
        self.conversation=Conversation(self.environment)
        self.environment.simulate_user=self.receive
        self.role_tools={role:sorted(self.environment.available_tools(role)) for role in self.roles}
        if ctx["method"]==SKILL:
            # Text-only modes may use a role even in a scenario with no tools for that role.
            for name,description in bridge.ROLE_DESCRIPTIONS.items():
                self.roles.setdefault(name,description)
                self.role_tools.setdefault(name,[])

    def receive(self,client,cfg,deadline):
        result=self.conversation.receive(client,cfg,deadline)
        if self.conversation.ended:
            bridge.accumulate(self.usage["user"],result["usage"])
            raise bridge.EpisodeLimit("user_end")
        return result

    def model(self,kind,messages,**options):
        if time.monotonic()>=self.deadline:
            raise bridge.EpisodeLimit("wall_time")
        if kind=="worker" and self.mode=="verify":
            messages=[dict(role="system",content=f"You are {self.dispatches[-1]['role']}. "
                      "Privately check the request against executed evidence and draft the next "
                      "action. Do not execute tools or claim anything was sent."),*messages[1:]]
        if kind=="worker" and (self.mode in ("verify","answer") or len(self.events)-self.base_calls>=7):
            options["tools"]=None
        reply=self.clients[kind].call(messages,deadline=self.deadline,timeout=180,
            max_tokens=bank.CONFIG["worker_tokens"] if kind=="worker" else CAP[self.ctx["method"]],**options)
        bridge.accumulate(self.usage[kind],reply["usage"])
        if reply["finish_reason"] not in ("stop","tool_calls"):
            raise bridge.EpisodeLimit("incomplete_"+kind)
        if not options.get("tools") and reply["tool_calls"]:
            raise bridge.EpisodeLimit("unexpected_tool_call")
        return reply

    def finish(self,text):
        if self.ctx["method"]==MAG and self.coordination and (
                self.coordination[-1].get("reason") or "").startswith("Max rounds"):
            return
        super().finish(text)

    def _execute(self,role,call):
        if self.mode in ("verify","answer"):
            raise ValueError("Text-only mode cannot execute tools")
        return super()._execute(role,call)


def execute(ctx,scenarios,send,*,gates=None,offline=False,book=None,**options):
    check()
    expected=context(ctx["method"],ctx["task"],ctx["phase"],ctx["variant"])
    if expected!=ctx or not __debug__:
        raise ValueError("Control identity mismatch")
    if not offline and gates is None:
        raise ValueError("Missing shared Data3 gates")
    if ctx["method"]==MAG and (book is not None or options):
        raise ValueError("Unexpected Magentic-One options")
    ledger=Ledger(ctx)
    wire=ControlWire(ledger,send)
    try:
        with data3(ledger,gates) if not offline else nullcontext():
            ep=Episode(ctx,scenarios,wire)
            try:
                if ctx["method"]==MAG:
                    reason=native_magentic.run(ep)
                else:
                    import control_ts_skill as skill
                    reason=skill.run(ep,book,**options)
            except bridge.EpisodeLimit as exc:
                reason=str(exc)
            ledger.finish()
            trace,evaluation=ep.result(ctx["method"],reason)
            trace.update(protocol=RUN,simulator_turns=ep.conversation.turns,control_context=ctx,
                         available_tools=ep.role_tools)
            if any(sum("tool" in x for x in d["observations"])>7 for d in ep.dispatches):
                raise ValueError("Dispatch tool overrun")
        if ledger.failed:
            raise RuntimeError("Incomplete control response")
        return (trace,evaluation),ledger,wire.responses
    except Exception as exc:
        ledger.finish()
        ledger.failed=True
        exc.ledger,exc.responses=ledger,wire.responses
        raise
