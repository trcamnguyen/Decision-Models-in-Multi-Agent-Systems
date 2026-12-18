import sys
from pathlib import Path
import unittest
from unittest.mock import patch
from types import SimpleNamespace

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import run_tau2_global_dynamic as run
from routerlab import tau2_dynamic as d
from tau2.data_model.message import AssistantMessage, UserMessage, ToolCall, ToolMessage


class TestDynamic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bundle=run.s.bundles("dual")
        cls.profiles=d.pool(cls.bundle)

    @unittest.skipUnless((run.s.OUT/"dual").exists(), "Requires archived Single traces")
    def test_freeze(self):
        self.assertEqual(sum(run.frozen()["scores"].values()),40)

    def test_pool(self):
        self.assertEqual(len(self.profiles),12)
        for role,(prompt,tools) in self.profiles.items():
            self.assertTrue(all(t.name.startswith(role.partition("_")[0]+"__") for t in tools))
            self.assertNotIn("<retail>",prompt)
        self.assertFalse(any("exchange" in t.name for t in self.profiles["retail_return"][1]))

    def test_privacy(self):
        self.assertNotIn("private",str(d.view([dict(role="user",content="Hi",raw_data="private")],None)))
        with self.assertRaises(ValueError):
            d.view([dict(role="tool",requestor="user",content="private")],None)

    def test_switch_reject_stop(self):
        a=d.Dynamic(tools=self.bundle[1],domain_policy=self.bundle[0],llm="mock")
        a.profiles=self.profiles
        a.routes=[]
        a.dispatch=d.Dispatch("retail",{"get_order_details","cancel_pending_order"},[])
        a.adapter=object()
        state=a.get_init_state()
        roles=["airline_booking","retail_lookup","STOP"]
        replies=[AssistantMessage(role="assistant",tool_calls=[ToolCall(id=str(i),requestor="assistant",name=n,arguments={})])
                 for i,n in enumerate(("airline__get_user_details","retail__cancel_pending_order"))]
        with patch.object(d,"decide",side_effect=[dict(choice=r,metadata={}) for r in roles]), patch.object(d,"generate",side_effect=replies) as worker:
            msg=UserMessage(role="user",content="Where is my order?")
            for i in range(2):
                reply,state=a.generate_next_message(msg,state)
                self.assertTrue(reply.tool_calls[0].name.startswith("unavailable__"))
                msg=ToolMessage(role="tool",id=str(i),requestor="assistant",content="error",error=True)
            reply,state=a.generate_next_message(msg,state)
            self.assertTrue(a.is_stop(reply))
            self.assertEqual(worker.call_count,2)
            self.assertEqual([r["status"] for r in a.dispatch.log],["wrong_domain","invalid"])
            self.assertEqual(a.routes[1]["state"]["previous_specialist"],roles[0])


if __name__=="__main__":
    unittest.main()
