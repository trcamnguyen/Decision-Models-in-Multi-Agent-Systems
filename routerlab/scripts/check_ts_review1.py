"""Offline integration and sealing for the matched test."""
import json
import os
import socket
from unittest.mock import patch
import psutil
from check_ts_sr_adapter import NativeFixture,locks
from audit_sandbox_v2 import splits
from pilot_ts_sr_adapter import compatible, ChatCompletion, _prepare
from routerlab import ts_frozen as f
from routerlab.toolsandbox import workflow
from ts_etp11 import assess


class Fixture(NativeFixture):
    def __call__(self,url,body,headers,timeout):
        names=[v["function"]["name"] for v in body.get("tools",[])]
        if names==["end_conversation"]:
            self.count+=1
            return dict(id="end",object="chat.completion",created=0,model=body["model"],
                usage=dict(prompt_tokens=11,completion_tokens=2,total_tokens=13,cost=0),
                choices=[dict(index=0,finish_reason="tool_calls",message=dict(role="assistant",content=None,
                    tool_calls=[dict(id="end",type="function",function=dict(name="end_conversation",arguments="{}"))]))])
        result=super().__call__(url,body,headers,timeout)
        kind=next(iter(body["questions"])) if "questions" in body else body.get("response_format",{}).get("json_schema",{}).get("name")
        if self.ctx["method"]=="M2" and kind=="screen" and not self.reviews:
            if "questions" in body:
                result["answers"][kind]["choice"]="ESCALATE"
            else:
                result["choices"][0]["message"]["content"]='{"action":"ESCALATE"}'
        if self.ctx["method"]=="Single":
            result["choices"][0]["message"]["content"]=json.dumps(dict(status="needs_input",
                message_to_user="Which record?",evidence_event_ids=[],blocked_tool=None))
        return result


def main():
    if not __debug__:
        raise RuntimeError("Enable assertions")
    real=socket.socket.connect
    def guard(sock,address):
        if not isinstance(address,tuple) or address[0] not in ("127.0.0.1","::1"):
            raise RuntimeError("External network disabled")
        return real(sock,address)
    with patch.dict(os.environ,OPENROUTER_API_KEY="fixture"),patch.object(socket.socket,"connect",guard), \
         patch.object(ChatCompletion,"model_validate",classmethod(compatible)):
        ids=splits()["test"]
        jobs=f.queue(ids)
        print(locks(),len(jobs),flush=True)
        scenarios,specs=_prepare(f.systems.native_config(),f.TEST,None,offline=True)
        tasks={t["task_id"]:t for t in specs}
        assert set(tasks)==ids
        print("mb",psutil.Process().memory_info().rss//2**20,psutil.virtual_memory().available//2**20,flush=True)
        seen=set()
        for ctx in jobs:
            if ctx["task"]!=sorted(ids)[0]:
                continue
            ctx=dict(ctx,phase="offline")
            fixture=Fixture(ctx)
            (t,e),ledger,replies=f.unit(ctx,tasks[ctx["task"]],fixture,scenarios=scenarios)
            reviews=[b for b in fixture.bodies if b.get("messages") and b["messages"][0]["content"]==f.REVIEW]
            assert len(ledger.attempts)==len(replies)==fixture.count and not ledger.failed
            assert t["termination_reason"] not in ("executor_error","invalid_router_output","simulator_error"),str(t["trajectory"][-1])[-410:]
            assert len(reviews)==fixture.reviews==int(ctx["method"]!="Single")
            assert f.controller.REVIEW==f.BASE
            assert t["framework"].get("sr_requests",0)==int(ctx["method"]=="M4")
            if ctx["method"]=="Single":
                assert t["simulator_turns"][-1]["ended"] and t["single_agent_dispatch_cap"]==7
            assess(t,e["metrics"])
            seen.add((ctx["method"],ctx["router"]))
            print(ctx["method"],ctx["router"],t["termination_reason"],fixture.count,flush=True)
        assert len(seen)==9
        print("OFFLINE OK")


if __name__=="__main__":
    main()
