import sys,unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import run_tau2_global_single as s
from routerlab import tau2_jev_litemas as core
from tau2.data_model.message import UserMessage,AssistantMessage,ToolCall

def call(key,tool="cancel_pending_order"):
    return AssistantMessage(role="assistant",tool_calls=[ToolCall(id=key,name="retail__"+tool,
        requestor="assistant",arguments={"order_id":key})])
def note(verdict):
    return AssistantMessage(role="assistant",content='{"verdict":"'+verdict+'","feedback":"check order id"}')

class TestCore(unittest.TestCase):
    def run_case(self,choices,answers,notes,steps,mode="original"):
        obj=SimpleNamespace(agent=SimpleNamespace(llm="mock",llm_args={},dispatch=core.d.Dispatch("retail",set(),[])),
                            step_count=0,max_steps=150,external=[])
        def step():
            msg,obj.state=obj.agent.generate_next_message(UserMessage(role="user",content="Cancel B"),obj.state)
            obj.external.append(msg)
            obj.step_count+=1
        obj.step=step
        with patch.object(core.base,"build_decision_adapter",return_value=(None,"mock")):
            core.attach(obj,s.bundles("dual"),revision_mode=mode)
        obj.state=obj.agent.get_init_state([AssistantMessage(role="assistant",content="Hi")])
        with patch.object(core.d,"decide",side_effect=[dict(choice=c,metadata={}) for c in choices]) as dec, \
             patch.object(core.base,"generate",side_effect=answers) as gen,patch.object(core,"review",side_effect=notes) as rev:
            for _ in range(steps):
                obj.step()
        self.assertEqual(dec.call_count,len(choices))
        self.assertEqual(gen.call_count,len(answers))
        self.assertEqual(rev.call_count,len(notes))
        self.assertEqual(sum(m.role=="user" for m in obj.state.messages),1)
        self.assertEqual(obj.step_count,steps)
        self.assertEqual(len(obj.external),1)
        self.assertNotIn("feedback",str(obj.state.messages))
        if notes:
            state=rev.call_args.args[0]
            self.assertNotIn("task_id",state)
            self.assertNotIn("<airline>",state["policy"])
            self.assertIn("unexecuted_proposal",state)
        return obj,gen
    def test_stop(self):
        a,_=self.run_case(["STOP"],[],[],1)
        self.assertTrue(a.agent.is_stop(a.external[0]))
    def test_read(self):
        a,_=self.run_case(["retail_executor"],[call("B","get_order_details")],[],1)
        self.assertEqual(a.external[0].tool_calls[0].name,"get_order_details")
    def test_pass(self):
        a,_=self.run_case(["retail_executor","PASS"],[call("B")],[],2)
        self.assertEqual(a.agent.routes[0]["outcome"],"executed")
    def test_accept(self):
        a,_=self.run_case(["retail_executor","ESCALATE"],[call("B")],[note("ACCEPT")],3)
        self.assertEqual(len(a.agent.dispatch.log),1)
    def test_revise(self):
        a,g=self.run_case(["retail_executor","ESCALATE","PASS"],[call("A"),call("B")],[note("REVISE")],4)
        self.assertEqual([e["id"] for e in a.agent.dispatch.log],["B"])
        self.assertIn("check order id",str(g.call_args))
        self.assertEqual(a.agent.routes[1]["repair_of"],1)
    def test_limit(self):
        a,_=self.run_case(["retail_executor"]+["ESCALATE"]*3+["STOP"],[call("A")]*3,[note("REVISE")]*3,8)
        self.assertEqual(a.agent.routes[-2]["outcome"],"withdrawn")
        self.assertNotIn("received",a.agent.routes[-1])
        self.assertFalse(a.agent.dispatch.log)
    def test_withdrawal(self):
        a,g=self.run_case(["retail_executor"]+["ESCALATE"]*3+["retail_executor","ESCALATE","ESCALATE","PASS"],
            [call("A") for _ in range(5)]+[call("B")],[note("REVISE") for _ in range(5)],13)
        records=a.agent.routes
        self.assertEqual(records[3]["withdrawal_of"],3)
        self.assertNotIn("repair_of",records[3])
        self.assertEqual(records[3]["received"],records[3]["state"]["last_private_review_of_unexecuted_draft"])
        self.assertIn("check order id",g.call_args_list[3].kwargs["messages"][0].content)
        self.assertEqual([r.get("repair_of") for r in records[4:]],[4,5])
        self.assertEqual([c["id"] for c in a.agent.dispatch.log],["B"])
    def test_different_role(self):
        a,g=self.run_case(["retail_executor"]+["ESCALATE"]*3+["airline_executor"],
            [call("A") for _ in range(3)]+[AssistantMessage(role="assistant",content="Please confirm.")],
            [note("REVISE") for _ in range(3)],8)
        self.assertNotIn("received",a.agent.routes[-1])
        self.assertNotIn("check order id",str(g.call_args))
    def test_different_history(self):
        record=dict(choice="retail_executor",at=4)
        core.deliver_withdrawal(record,dict(outcome="withdrawn",choice="retail_executor",at=3),2)
        self.assertNotIn("received",record)
    def test_invalid(self):
        for v in ['{"verdict":"REVISE"}','{}','no']:
            with self.assertRaises(ValueError):core.parse(v)
    def test_private_revision(self):
        a,g=self.run_case(["retail_executor","ESCALATE","PASS"],[call("A"),call("B")],
                          [note("REVISE")],4,mode="action")
        initial,repair=[c.kwargs["messages"] for c in g.call_args_list]
        self.assertEqual(len(repair),len(initial)+1)
        self.assertEqual(repair[1:-1],initial[1:])
        self.assertIn("check order id",repair[-1].content)
        self.assertNotIn("check order id",str(repair[:-1]))
        self.assertNotIn("PRIVATE REVISION",str(a.state.messages))
        self.assertEqual([c["id"] for c in a.agent.dispatch.log],["B"])
    def test_rethink_has_no_review(self):
        rec={"received":{"proposal":{"calls":[{"name":"example","args":{}}]},"feedback":"check order id"}}
        h=[UserMessage(role="user",content="hello")]
        control=core.expert_messages("policy",h,rec,"rethink")
        treatment=core.expert_messages("policy",h,rec,"action")
        self.assertNotIn("check order id",str(control))
        self.assertEqual(control[-1].content.replace("Reconsider the draft independently.",
                         "check order id"),treatment[-1].content)
        self.assertEqual(len(h),1)
        self.assertEqual(core.expert_messages("policy",h,{},"action")[0].content,"policy")
    def test_prerequisite_reappears_only_at_repair(self):
        a,g=self.run_case(["retail_executor"]+["ESCALATE"]*3+["retail_executor","PASS"],
            [call("A") for _ in range(3)]+[call("B")],
            [note("REVISE") for _ in range(3)],9,mode="prerequisite")
        inputs=[x.kwargs["messages"] for x in g.call_args_list]
        self.assertNotIn("PRIVATE REVISION",str(inputs[0]))
        for messages in inputs[1:]:
            self.assertIn("check order id",messages[-1].content)
            self.assertIn("unmet prerequisite",messages[-1].content)
            self.assertNotIn("check order id",str(messages[:-1]))
            self.assertEqual(len(messages),len(inputs[0])+1)
        self.assertEqual(a.agent.routes[-1]["withdrawal_of"],3)
        self.assertEqual([r["id"] for r in a.agent.dispatch.log],["B"])
        self.assertNotIn("PRIVATE REVISION",str(a.state.messages))
if __name__=="__main__":unittest.main()
