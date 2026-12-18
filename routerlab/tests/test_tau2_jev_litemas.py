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
    def run_case(self,choices,answers,notes,steps):
        obj=SimpleNamespace(agent=SimpleNamespace(llm="mock",llm_args={},dispatch=core.d.Dispatch("retail",set(),[])),
                            step_count=0,max_steps=150,external=[])
        def step():
            msg,obj.state=obj.agent.generate_next_message(UserMessage(role="user",content="Cancel B"),obj.state)
            obj.external.append(msg)
            obj.step_count+=1
        obj.step=step
        with patch.object(core.base,"build_decision_adapter",return_value=(None,"mock")):
            core.attach(obj,s.bundles("dual"))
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
        self.assertFalse(a.agent.dispatch.log)
    def test_invalid(self):
        for v in ['{"verdict":"REVISE"}','{}','no']:
            with self.assertRaises(ValueError):core.parse(v)
if __name__=="__main__":unittest.main()
