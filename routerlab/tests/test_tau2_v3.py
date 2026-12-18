"""Offline V3 checks. No live model or simulated episode."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from run_tau2_global_v3 import s,v3,d
from tau2.data_model.message import AssistantMessage,UserMessage,ToolMessage,ToolCall

def reply(text):
    return AssistantMessage(role="assistant",content=text)


class V3Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bundle=s.bundles("dual")
        cls.pool=v3.profiles(cls.bundle)

    def test_inventory(self):
        self.assertEqual(len(self.pool),9)
        self.assertEqual(set(dict(v3.CONTRACT.options)),set(self.pool)|{"STOP"})
        for role,(_,tools) in self.pool.items():
            dom,kind=role.split("_")
            expected={t.name for t in self.bundle[1] if t.name.startswith(dom+"__")} if kind=="executor" else set()
            self.assertEqual({t.name for t in tools},expected)

    def test_privacy(self):
        with self.assertRaises(ValueError):
            v3.evidence([dict(role="tool",requestor="user",content="hidden")],"analyst")
        history=[reply("proposal"),UserMessage(role="user",content="request"),
                 AssistantMessage(role="assistant",content="preamble",tool_calls=[
                    ToolCall(id="X",requestor="assistant",name="retail__get_order_details",arguments={})]),
                 ToolMessage(role="tool",requestor="assistant",id="X",content="real")]
        analytical=str(v3.evidence(v3.clean(history),"analyst"))
        review=str(v3.evidence(v3.clean(history),"reviewer"))
        self.assertNotIn("proposal",analytical)
        self.assertIn("proposal",review)
        self.assertIn("real",analytical)
        self.assertNotIn("preamble",analytical+review)
        self.assertEqual(history[2].content,"preamble")

    def test_citations(self):
        for message in ['{"finding":"possible","evidence":["e45"]}',
                        '{"finding":"Choose the next agent","evidence":["e1"]}',"not json"]:
            self.assertIsNone(v3.parse_note(reply(message),[dict(ref="e1")])[0])

    def test_all_routes_are_jev(self):
        initial=SimpleNamespace(llm="test",llm_args={},dispatch=d.Dispatch("retail",set(),[]))
        obj=SimpleNamespace(agent=initial,step_count=0)
        history=[]
        def step():
            text,obj.state=obj.agent.generate_next_message(obj.incoming,obj.state)
            history.append(text)
            obj.step_count+=1
        obj.step=step
        with patch.object(v3,"build_decision_adapter",return_value=(None,object())):
            v3.attach(obj,self.bundle)
        obj.state=obj.agent.get_init_state([reply("Hello")])
        obj.incoming=UserMessage(role="user",content="Where is my order?")
        roles=["retail_analyst","retail_reviewer","retail_executor","retail_executor","STOP"]
        outputs=[reply('{"finding":"First fact","evidence":["e1"]}'),
                 reply('{"finding":"Second fact","evidence":["e0"]}'),
                 AssistantMessage(role="assistant",content="not spoken",tool_calls=[
                     ToolCall(id="A",name="retail__get_order_details",requestor="assistant",arguments={})]),
                 reply("Here is the order")]
        with patch.object(d,"decide",side_effect=[dict(choice=r,metadata={}) for r in roles]) as router, \
             patch.object(v3,"generate",side_effect=outputs) as worker:
            obj.step()
            obj.step()
            self.assertEqual(obj.step_count,2)
            self.assertEqual(len(history),0)
            self.assertEqual(len(obj.state.messages),2)
            obj.step()
            self.assertEqual(history[-1].tool_calls[0].name,"get_order_details")
            obj.incoming=ToolMessage(role="tool",requestor="assistant",id="A",content="found")
            obj.step()
            obj.incoming=UserMessage(role="user",content="Thank you")
            obj.step()
            self.assertTrue(obj.agent.is_stop(history[-1]))
            self.assertEqual(router.call_count,5)
            self.assertEqual(worker.call_count,4)
            self.assertEqual(obj.step_count,5)
            self.assertNotIn("First fact",str(worker.call_args_list[1]))
            self.assertNotIn("First fact",str(router.call_args_list))
            self.assertIn("First fact",str(worker.call_args_list[2]))
            self.assertIn("Second fact",str(worker.call_args_list[2]))
            self.assertNotIn("not spoken",str(router.call_args_list))
            self.assertNotIn("not spoken",str(worker.call_args_list[3]))
            self.assertEqual([r["choice"] for r in obj.agent.routes],roles)


if __name__=="__main__":
    unittest.main()
