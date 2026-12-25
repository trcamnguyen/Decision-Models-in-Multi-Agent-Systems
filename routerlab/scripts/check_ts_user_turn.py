"""Offline only. Native environment, scripted replies, no pilot outcome substitution."""
import json
import os
import socket
from unittest.mock import patch

from openai.types.chat import ChatCompletion

from audit_ts_sr_pilot import SRC, OUT, MANIFEST, read, sha, lines
from check_ts_sr_adapter import locks
from pilot_ts_sr_adapter import compatible
from routerlab import ts_user_turn as turns
from routerlab.litemas_v2 import systems, SPEC
from routerlab.toolsandbox.native_cli import _prepare


class Tape:
    def __init__(self, folder, follow):
        self.follow = follow
        self.index = self.user = self.route = self.expert = 0
        self.deadlines = []
        self.channel = []
        self.queue = [x["reply"] for x in lines(folder/"responses.jsonl")] if folder else []
        self.saw_update = False
        if folder:
            assert all(sha(folder/k)==h for k,h in read(folder/"locked.json").items())
            assert not any(a["role"]=="simulator" for a in read(folder/"attempt.json")["ledger"]["attempts"])

    def __call__(self,url,body,headers,timeout):
        i=self.index
        self.index+=1
        names=[t["function"]["name"] for t in body.get("tools",[])]
        simulator=names==["end_conversation"]
        if not simulator:
            assert "end_conversation" not in names
            if not self.user:
                assert "10293847563" not in json.dumps(body), "Private goal leaked"
        if i < len(self.queue):
            assert not simulator
            return self.queue[i]
        base=dict(model=body["model"], provider="fixture",id=f"offline-{i}",created=0,
                  usage=dict(prompt_tokens=12,completion_tokens=5,total_tokens=17,cost=0),
                  object="chat.completion")

        def chat(text=None,tool=None,args=None):
            msg=dict(role="assistant",content=text)
            if tool:
                msg["tool_calls"]=[dict(type="function",id=f"call-{i}",
                    function=dict(name=tool,arguments=json.dumps(args or {})))]
            return dict(base,choices=[dict(index=0,message=msg,finish_reason="tool_calls" if tool else "stop")])

        if simulator:
            self.user+=1
            assert body["max_tokens"]==512
            assert body["messages"][-1]["role"]=="user"
            assert "10293847563" in str(body["messages"])
            if self.user==1 and self.follow:
                return chat("Please change Homer S's phone number to +10293847563.")
            return chat(tool="end_conversation")
        schema=body.get("response_format",{}).get("json_schema",{}).get("name")
        if "questions" in body or schema in ("screen","next_toolsandbox_action","next_action"):
            typed="questions" in body
            kind=next(iter(body["questions"])) if typed else schema
            state=body["state"] if typed else json.loads(body["messages"][1]["content"])["state"]
            if kind=="screen":
                action="PASS"
            else:
                assert state["user_dialogue"][-1]["content"].endswith("+10293847563.")
                assert state["budget"]["executor_steps_remaining"]==11-self.route
                if not self.route:
                    assert state["completion"]=="open" and not state["pending_reply"]
                action="transactional_action_executor" if not self.route else "STOP"
                self.route+=1
            if typed:
                return dict(base,answers={kind:dict(choice=action)})
            return chat(json.dumps(dict(action=action)))
        assert "10293847563" in str(body["messages"]) or not self.user
        if self.user:
            self.saw_update=True
        self.expert+=1
        # Synthetic reactions for interface tests, not model decisions or benchmark labels.
        if self.follow=="clarify":
            return chat(json.dumps(dict(status="needs_input",message_to_user="Which contact?",
                                        evidence_event_ids=[],blocked_tool=None)))
        if self.expert==1 and "search_contacts" in names:
            return chat(tool="search_contacts",args=dict(name="Homer S"))
        facts=json.loads(body["messages"][1]["content"])
        assert "task_id" not in facts
        first=next((json.loads(m["content"])["event_id"] for m in body["messages"] if m["role"]=="tool"), "tool-2")
        return chat(json.dumps(dict(status="complete",message_to_user="Contact lookup completed.",
                                    evidence_event_ids=[first],blocked_tool=None)))


def check(specs,scenarios):
    out=[]
    for folder in sorted(p for p in SRC.glob("*_*") if p.name[:2] in ("25","26","27","28")):
        ctx=dict(read(folder/"context.json"),phase="offline",run="offline-turn")
        old=read(folder/"trace.json")
        assert old["trajectory"][-1]["router_state"]["user_dialogue"]==[
            dict(role="user",content="Who did I talk to last")]
        assert all("10293847563" not in str(s["router_state"]) for s in old["trajectory"])
        for follow in (False,True):
            tape=Tape(folder,follow)
            (t,e),ledger,replies=turns.unit(ctx,specs[ctx["task"]],tape,scenarios=scenarios)
            summary=dict(router=ctx["router"],followup=follow,steps=t["executor_steps"],tools=t["tool_calls"],
                         simulator_calls=tape.user,termination=t["termination_reason"],recorded_calls=len(tape.queue))
            print(summary,flush=True)
            assert t["termination_reason"]=="policy_stop",str(t["trajectory"][-1].get("executor_error"))
            assert t["executor_steps"]==1+int(follow)
            assert tape.user==1+int(follow) and tape.saw_update==follow
            assert len(t["trajectory"])==2+2*int(follow)
            assert t["trajectory"][1]["termination"]== (not follow)
            assert t["simulator_turns"][-1]["ended"] and t["finalization"]["response_emitted"]
            assert t["usage"]["user_simulator_input_tokens"]==12*tape.user
            assert len(replies)==len(ledger.attempts)==tape.index
            assert t["framework"]["sr_requests"]==old["framework"]["sr_requests"]
            assert t["tool_calls"]==old["tool_calls"]+int(follow)
            assert len([a for a in ledger.attempts if a["role"]=="simulator"])==tape.user
            assert e["task_id"]==ctx["task"]
            out.append(summary)
    assert len(out)==8
    return out


def main():
    assert __debug__
    connect=socket.socket.connect
    def guard(sock,address):
        if not isinstance(address,tuple) or address[0] not in ("127.0.0.1","::1"):
            raise AssertionError("Offline only")
        return connect(sock,address)
    with patch.dict(os.environ,OPENROUTER_API_KEY="fixture"),patch.object(socket.socket,"connect",guard), \
            patch.object(ChatCompletion,"model_validate",classmethod(compatible)):
        print(locks(),flush=True)
        scenarios,tasks=_prepare(systems.native_config(),MANIFEST,None,offline=True)
        outcomes=check({x["task_id"]:x for x in tasks},scenarios)
        (OUT/"user_turn_offline.json").write_text(json.dumps(outcomes,indent=2)+"\n",encoding="utf8")


if __name__=="__main__":
    main()
