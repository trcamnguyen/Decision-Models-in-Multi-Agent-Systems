"""Offline draft lifecycle checks."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from run_tau2_global_v32 import impl, v3, s, protocol_and_jobs
from tau2.data_model.message import AssistantMessage, UserMessage, ToolCall


def draft(value):
    return AssistantMessage(role="assistant",content="not customer speech",
        tool_calls=[ToolCall(id=value,requestor="assistant",name="retail__cancel_pending_order",
                             arguments=dict(order_id=value,reason="other"))])


class DraftTests(unittest.TestCase):
    def setUp(self):
        obj=SimpleNamespace(agent=SimpleNamespace(llm="mock",llm_args={},dispatch=v3.d.Dispatch("retail",set(),[])),
                            step_count=0,max_steps=150,external=[])
        def step():
            msg,obj.state=obj.agent.generate_next_message(obj.message,obj.state)
            obj.external.append(msg)
            obj.step_count+=1
        obj.step=step
        with patch.object(v3,"build_decision_adapter",side_effect=[(None,"normal"),(None,"pending")]):
            impl.attach(obj,s.bundles("dual"))
        obj.state=obj.agent.get_init_state([AssistantMessage(role="assistant",content="Hi")])
        obj.message=UserMessage(role="user",content="Cancel B")
        self.obj=obj

    def perform(self,choices,outputs):
        with patch.object(v3.d,"decide",side_effect=[dict(choice=c,metadata={})for c in choices]) as decide, \
             patch.object(v3,"generate",side_effect=outputs) as generate:
            for _ in choices:
                self.obj.step()
        self.assertEqual(self.obj.step_count,len(choices))
        self.assertEqual(len(self.obj.external),1)
        self.assertEqual(len([m for m in self.obj.state.messages if m.role=="user"]),1)
        return decide.call_args_list,generate.call_args_list

    def test_reconsider(self):
        note=AssistantMessage(role="assistant",content='{"finding":"Mismatch with customer","evidence":["draft1","e1"]}')
        decisions,outputs=self.perform(["retail_executor","retail_reviewer","retail_executor","EXECUTE"],
                                       [draft("A"),note,draft("B")])
        self.assertEqual([c.args[0] for c in decisions],["normal","pending","pending","pending"])
        self.assertNotIn("Mismatch with customer",str(decisions))
        self.assertIn("Mismatch with customer",str(outputs[2]))
        self.assertIn("draft1",str(outputs[1]))
        self.assertNotIn("not customer speech",str(outputs[1]))
        self.assertEqual([x["id"] for x in self.obj.agent.dispatch.log],["B"])
        self.assertEqual(self.obj.external[0].tool_calls[0].arguments["order_id"],"B")

    def test_stop(self):
        self.perform(["retail_executor","STOP"],[draft("A")])
        self.assertTrue(self.obj.agent.is_stop(self.obj.external[0]))
        self.assertFalse(self.obj.agent.dispatch.log)
        self.assertEqual(len(self.obj.state.messages),2)

    def test_execute(self):
        self.perform(["retail_executor","EXECUTE"],[draft("B")])
        self.assertEqual(self.obj.external[0].tool_calls[0].name,"cancel_pending_order")
        self.assertEqual(len(self.obj.agent.dispatch.log),1)

    def test_read(self):
        read=draft("B")
        read.tool_calls[0].name="retail__get_order_details"
        self.perform(["retail_executor"],[read])
        self.assertEqual(self.obj.external[0].tool_calls[0].name,"get_order_details")

    @unittest.skipUnless((s.OUT/"dual").exists(), "Requires archived V1-V3.1 traces")
    def test_reference(self):
        config,jobs=protocol_and_jobs()
        self.assertEqual(len(jobs),54)
        self.assertEqual(len(config["writes"]),19)


if __name__=="__main__":
    unittest.main()
