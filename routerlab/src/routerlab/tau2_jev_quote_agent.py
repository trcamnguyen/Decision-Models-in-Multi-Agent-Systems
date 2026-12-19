"""Opt-in quote review before the first service write; no policy overrides."""
from . import tau2_jev_litemas as core
from . import tau2_jev_quote as q


class QuoteAgent(core.Core):
    waiting = None
    has_proposed_write = False

    def dispatch_reply(self,state,role,reply):
        if not self.has_proposed_write and not reply.tool_calls and q.PRICE.search(reply.content or ""):
            h=core.base.clean(state.messages)
            evidence=dict(public_events=self.project(h,role)["public_events"],policy=self.rules[role],
                          unsent_message=reply.content)
            gate=core.decision(self.quote_adapter,evidence)
            rec=self.routes[-1]["quote"]=dict(gate=gate)
            if gate["choice"]=="ESCALATE":
                rec["draft"]=reply.model_dump(mode="json")
                self.waiting=(role,reply)
                self.hold()
            if gate["choice"]!="PASS":
                raise ValueError("Invalid quote screen")
        return super().dispatch_reply(state,role,reply)

    def generate_next_message(self,message,state):
        if self.waiting:
            role,draft=self.waiting
            rec=self.routes[-1]["quote"]
            if "review" not in rec:
                reply=q.price_review(rec["gate"]["state"])
                rec["review"]=core.parse(reply.content)
                rec["raw"]=reply.model_dump(mode="json")
                if rec["review"]["verdict"]=="REVISE":
                    self.hold()
            final=draft
            if rec["review"]["verdict"]=="REVISE":
                h=core.base.clean(state.messages)
                msgs=q.messages(self.profiles[role][0],h,draft.content,rec["review"]["feedback"])
                final=core.base.generate(model=self.llm,tools=None,call_name="agent_response",
                                         messages=msgs,**self.llm_args)
                if final.tool_calls or not (final.content or "").strip():
                    raise ValueError("Quote revision must be a customer message")
                rec["replacement"]=final.model_dump(mode="json")
            self.waiting=None
            self.pending=False
            return super().dispatch_reply(state,role,final)
        try:
            return super().generate_next_message(message,state)
        finally:
            if self.draft:
                self.has_proposed_write=True


def attach(obj,bundle):
    # Reuse the Core initializer while keeping the archived implementation unchanged.
    from unittest.mock import patch
    with patch.object(core,"Core",QuoteAgent):
        obj=core.attach(obj,bundle,revision_mode="prerequisite")
    _,obj.agent.quote_adapter=core.base.build_decision_adapter(core.d.ROUTER,contract=q.GATE)
    return obj
