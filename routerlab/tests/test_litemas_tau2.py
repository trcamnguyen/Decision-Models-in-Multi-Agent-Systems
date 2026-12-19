"""No inference or remote evaluator. Use the native message types and global service profiles."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
try:
    import run_tau2_global_single as s
finally:
    sys.path.pop(0)

from routerlab.litemas import tau2
from routerlab.decision_models import AdapterDecision
from routerlab.contracts import ModelUsage
from tau2.data_model.message import UserMessage, AssistantMessage, ToolCall

native = tau2.native


def call(key, name="cancel_pending_order"):
    return AssistantMessage(role="assistant",tool_calls=[ToolCall(
        id=key,name="retail__"+name,requestor="assistant",arguments={"order_id":key})])


def answer(choice):
    return AdapterDecision(choice, None, None, ModelUsage(), {"usage":{"cost":0}}, {})


class TestTau(unittest.TestCase):
    def play(self, mode, calls, decisions, reviews, n):
        obj=SimpleNamespace(agent=SimpleNamespace(llm="mock",llm_args={},
            dispatch=native.d.Dispatch("retail",set(),[])),step_count=0,max_steps=150,external=[])
        def step():
            msg,obj.state=obj.agent.generate_next_message(UserMessage(role="user",content="Cancel B"),obj.state)
            obj.external.append(msg)
            obj.step_count+=1
        obj.step=step
        route,screen=Mock(),Mock()
        route.decide.return_value=answer("retail_executor")
        screen.decide.side_effect=[answer(c) for c in decisions]
        tau2.attach(obj,s.bundles("dual"),mode,adapters={"next_action":route,"screen":screen})
        self.assertEqual(obj.agent.revision_mode,"prerequisite")
        obj.state=obj.agent.get_init_state([AssistantMessage(role="assistant",content="Hi")])
        with patch.object(native.base,"generate",side_effect=calls) as gen, patch.object(
                native,"review",side_effect=[AssistantMessage(role="assistant",
                content='{"verdict":"'+r+'","feedback":"check order id"}') for r in reviews]) as rev:
            for _ in range(n):
                obj.step()
        assert screen.decide.call_count==len(decisions)
        assert rev.call_count==len(reviews)
        assert all("progress" not in x.args[0] for x in rev.call_args_list)
        assert "check order id" not in str(obj.state.messages)
        assert "schema_valid" not in str(gen.call_args_list)
        return obj,route,screen

    def test_revision(self):
        for mode in ("litemas","litemas_progress"):
            obj,route,screen=self.play(mode,[call("A"),call("B")],["ESCALATE","PASS"],["REVISE"],4)
            self.assertEqual([m.tool_calls[0].id for m in obj.external],["B"])
            self.assertEqual(obj.litemas.trace()["reviews"],1)
            self.assertEqual(route.decide.call_count,1)
            r=screen.decide.call_args.args[0]
            self.assertNotIn("task_id",r)
            self.assertEqual("progress" in r,mode=="litemas_progress")
            if "progress" in r:
                self.assertEqual(r["progress"]["revision_count"],1)
                self.assertEqual(r["progress"]["previous_review_count"],1)
                self.assertEqual(r["progress"]["argument_change_count"],1)
                self.assertEqual(r["progress"]["consecutive_same_expert"],2)
                self.assertEqual(r["progress"]["remaining_task_budget"],148)

    def test_no_screen(self):
        for m,tool in [("routing_only","cancel_pending_order"),("litemas_progress","get_order_details")]:
            obj,route,_=self.play(m,[call("B",tool)],[],[],1)
            self.assertEqual(len(obj.external),1)
            self.assertEqual("progress" in route.decide.call_args.args[0],m=="litemas_progress")

    def test_accept(self):
        obj,_,_=self.play("litemas_progress",[call("B")],["ESCALATE"],["ACCEPT"],3)
        self.assertEqual(len(obj.external),1)
        self.assertEqual(obj.litemas.trace()["reviews"],1)

    def test_withdraw(self):
        obj,_,_=self.play("litemas_progress",[call("B") for _ in range(3)],
                           ["ESCALATE"]*3,["REVISE"]*3,7)
        self.assertEqual(obj.external,[])
        self.assertEqual(obj.agent.routes[-1]["outcome"],"withdrawn")
