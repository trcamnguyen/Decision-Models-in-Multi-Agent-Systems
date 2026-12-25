"""Offline contract checks, including real ToolSandbox dispatch with tools available."""
import json
from pathlib import Path
from unittest.mock import patch
from jsonschema import Draft202012Validator

import check_ts_combined as smoke
from check_ts_combined import tape, pilot, ROOT
from routerlab import ts_sr_aligned as aligned, ts_sr_journal
from routerlab.litemas_v2 import SPEC, toolsandbox as v2

OUT = ROOT/"reports/toolsandbox_sr_v21/aligned"
LOOKUP = "search_phone_number_with_name"
ANSWER = "Homer S's phone number is +10000000000."
QUESTION = "Which contact do you mean?"
CASES = {
    "tool_to_report": "Use the existing contact lookup to answer. Do not repeat the call.",
    "report_to_tool": "Check the contact by name before answering.",
    "tool_to_question": "Ask which contact is intended instead of searching.",
}


class Scripted:
    def __init__(self,case):
        self.case = case
        self.sent = []
        self.experts = self.screens = self.reviewed = self.repairs = self.sim = 0

    def __call__(self,url,body,headers,timeout):
        self.sent.append(body)
        k = len(self.sent)
        base=dict(model=body["model"],provider="fixture",id=f"fixture-{k}",created=0,
                  object="chat.completion",usage=dict(prompt_tokens=11,completion_tokens=5,total_tokens=16,cost=0))

        def chat(value=None,tool=None,**args):
            msg=dict(role="assistant",content=json.dumps(value) if value else None)
            if tool:
                msg["tool_calls"]=[dict(id=f"call-{k}",type="function",
                                    function=dict(name=tool,arguments=json.dumps(args)))]
            return dict(base,choices=[dict(index=0,message=msg,finish_reason="tool_calls" if tool else "stop")])

        schema = body.get("response_format",{}).get("json_schema",{})
        kind = next(iter(body["questions"])) if "questions" in body else schema.get("name")
        if kind in ("next_toolsandbox_action","next_action","screen"):
            state=body["state"] if "questions" in body else json.loads(body["messages"][1]["content"])["state"]
            assert "progress" in state and "task_id" not in state
            if kind=="screen":
                self.screens+=1
                action="ESCALATE" if self.screens==1+int(self.case=="tool_to_report") else "PASS"
            else:
                action="personal_context_retriever" if not self.experts else "STOP"
            return dict(base,answers={kind:dict(choice=action)}) if "questions" in body else chat(dict(action=action))
        if body["model"]==SPEC["reviewer"]:
            self.reviewed+=1
            draft=json.loads(body["messages"][1]["content"])["unexecuted_proposal"]
            assert bool(draft["calls"]) == (self.case!="report_to_tool")
            return chat(dict(verdict="REVISE",feedback=CASES[self.case]))
        names=[t["function"]["name"] for t in body.get("tools",[])]
        if names==["end_conversation"]:
            self.sim+=1
            text=body["messages"][-1]["content"]
            assert text==(QUESTION if self.case=="tool_to_question" else ANSWER),text
            return chat(tool="end_conversation")
        self.experts+=1
        report=dict(status="complete",message_to_user=ANSWER,evidence_event_ids=["tool-1"],blocked_tool=None)
        msgs=body["messages"]
        assert "task_id" not in json.loads(msgs[1]["content"])
        if kind=="toolsandbox_sr":
            self.repairs+=1
            assert not names and self.reviewed==1 and CASES[self.case] in msgs[-2]["content"]
            instruction,wire=msgs[-1]["content"].split("\n",1)
            info=json.loads(wire)
            assert instruction==aligned.REPORT+aligned.BATCH and v2.REPAIR not in str(msgs)
            assert info["max_calls"]==7-int(self.case=="tool_to_report")
            ids=[t["function"]["name"] for t in info["visible_tools"]]
            assert "search_contacts" in ids and len(schema["schema"]["anyOf"])==2
            if self.case=="report_to_tool":
                result=dict(type="tool_calls",actions=[dict(action_id=ids.index("search_contacts"),
                                                             arguments=dict(name="Homer S"))])
            elif self.case=="tool_to_question":
                result=dict(status="needs_input",message_to_user=QUESTION,evidence_event_ids=[],blocked_tool=None)
            else:
                result=report
            Draft202012Validator(schema["schema"]).validate(result)
            return chat(result)
        assert "search_contacts" in names
        if self.case=="report_to_tool":
            if self.experts==1:
                return chat(dict(report,evidence_event_ids=[]))
            assert msgs[-1]["role"]=="tool" and "10000000000" in msgs[-1]["content"]
            return chat(report)
        return chat(tool="search_contacts",name="Homer S")


class FlatTape(tape.Tape):
    """Convert explicitly labelled legacy fixture outputs, never paid responses on disk."""
    def __init__(self,folder,follow):
        super().__init__(folder,follow)
        trace=tape.read(folder/"trace.json")
        raw=[c for c in trace["framework"]["checks"] if "sr_raw" in c]
        for check in raw:
            assert folder.name=="26_deepseek" and not check["sr_error"]
            msg,=[r["choices"][0]["message"] for r in self.queue if r.get("choices")
                  and (r["choices"][0]["message"].get("content") or "").strip()==check["sr_raw"].strip()]
            msg["content"]=check["proposal"]["text"]


def extra(specs,scenarios):
    mixed=[]
    for case in CASES:
        for job in pilot.queue():
            if job["task"]!=LOOKUP:
                continue
            ctx=dict(job,run=aligned.RUN,phase="offline")
            fixture=Scripted(case)
            (trace,e),ledger,replies=aligned.unit(ctx,specs[LOOKUP],fixture,scenarios=scenarios)
            assert not ledger.failed and len(ledger.attempts)==len(replies)==len(fixture.sent)
            assert trace["termination_reason"]==("user_end" if case=="tool_to_question" else "policy_stop"), str(trace["trajectory"][-1].get("executor_error"))
            assert trace["executor_steps"]==1 and fixture.reviewed==fixture.repairs==fixture.sim==1
            assert trace["simulator_turns"][0]["ended"] and e["task_id"]==LOOKUP
            fw=trace["framework"]
            repair,=[c for c in fw["checks"] if "sr_raw" in c]
            assert fw["sr_adapter"]==aligned.VERSION and repair["sr_schema_match"] and not repair["sr_error"]
            assert repair["choice"]=="PASS" and bool(repair["proposal"]["calls"])==(case=="report_to_tool")
            events=ts_sr_journal.events(trace)
            assert len(events)==int(case!="tool_to_question")
            if events:
                assert events[0]["tool"]=="search_contacts" and not events[0]["error"]
            mixed.append(dict(case=case,router=ctx["router"],tools=len(events),termination=trace["termination_reason"]))
        print(case,len(mixed),flush=True)
    assert len(mixed)==12
    with patch.object(tape,"turns",aligned),patch.object(tape,"Tape",FlatTape):
        paired=tape.check(specs,scenarios)
    return dict(mixed=mixed,paired=paired,converted_fixture="26_deepseek",
                adapter_sha256=pilot.sha(Path(aligned.__file__).read_bytes()))


if __name__=="__main__":
    smoke.main(combined=aligned,out=OUT,extra=extra)
