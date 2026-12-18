"""Offline tests for richer router observations."""
import sys
from pathlib import Path
import unittest
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from run_tau2_global_v31 import s, v3, impl
from tau2.data_model.message import UserMessage, AssistantMessage


class RichStateTests(unittest.TestCase):
    def test_history(self):
        messages = [dict(role="user",content="original"),
                    dict(role="tool",requestor="assistant",content="x"*3100+"retained")]
        v = impl.view(messages+[dict(role="assistant",content="speech")]*14, None, 34)
        self.assertEqual(v["remaining_native_steps"],34)
        self.assertEqual(len(v["public_events"]),12)
        self.assertEqual(v["public_events"][0]["text"],"original")
        self.assertTrue(v["public_events"][1]["text"].endswith("retained"))
        with self.assertRaises(ValueError):
            impl.view([dict(role="tool",requestor="user",content="private")],None,34)

    def test_attach(self):
        obj = SimpleNamespace(step_count=4,max_steps=150,
            agent=SimpleNamespace(llm="test",llm_args={},dispatch=None))
        def step():
            obj.agent.generate_next_message(UserMessage(role="user",content="hi"),obj.state)
        obj.step=step
        with patch.object(v3,"build_decision_adapter",return_value=(None,object())) as make:
            impl.attach(obj,s.bundles("dual"))
        self.assertEqual(make.call_args.args[0].checkpoint,"baseten/mammoth-1")
        obj.state=obj.agent.get_init_state([AssistantMessage(role="assistant",content="Hello")])
        with patch.object(v3.d,"decide",return_value=dict(choice="STOP",metadata={})) as choose:
            obj.step()
        self.assertEqual(choose.call_args.args[1]["remaining_native_steps"],146)
        self.assertTrue(obj.agent.stopped)


if __name__=="__main__":
    unittest.main()
