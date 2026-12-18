"""Run offline with the tau2 virtual environment and routerlab/src in sys.path."""
import json
import importlib.util
import unittest
from pathlib import Path
from types import SimpleNamespace


class Pilot(unittest.TestCase):
    def test_nested_sample(self):
        base = Path(__file__).resolve().parents[1] / "manifests"
        for domain in ("airline", "retail"):
            def load(n):
                return json.loads((base / f"{domain}_text_pilot{n}_s42.json").read_text("utf8"))
            sample = load(15)
            self.assertEqual(15, len({i["canonical_task_id"] for i in sample["episodes"]}))
            self.assertTrue(all(i in load(24)["episodes"] for i in sample["episodes"]))
            self.assertEqual(0, sample["sampling"]["test_overlap"])
            self.assertEqual(15 if domain=="airline" else 0, sample["sampling"]["official50_overlap"])


@unittest.skipUnless(importlib.util.find_spec("tau2"), "needs the native tau2 environment")
class GlobalBoundary(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from routerlab import tau2_global
        cls.g = tau2_global

    def test_namespace_and_context(self):
        from tau2.data_model.message import AssistantMessage, ToolCall
        d = self.g.Dispatch("airline", {"get_user_details"}, [])
        names = ["airline__get_user_details", "retail__get_user_details",
                 "get_user_details", "airline__cancel_pending_order"]
        msg = AssistantMessage(role="assistant", tool_calls=[
            ToolCall(id=str(i), name=n, arguments={}) for i,n in enumerate(names)])
        output = d.decode(msg)
        self.assertEqual([t.name for t in msg.tool_calls], names)
        self.assertEqual(output.tool_calls[0].name, "get_user_details")
        self.assertEqual([x["status"] for x in d.log], ["ok", "wrong_domain", "invalid", "invalid"])
        env = self.g.registry.get_env_constructor("airline")()
        for call in output.tool_calls[1:]:
            self.assertTrue(env.get_response(call).error)

    def test_ticket_whitelist(self):
        fields = SimpleNamespace(reason_for_call="Need help",domain="secret",known_info="zip",
                                 task_instructions="ask",unknown_info=None)
        task = SimpleNamespace(user_scenario=SimpleNamespace(instructions=fields),
                               evaluation_criteria="secret",id="secret")
        ticket = self.g.ticket_for("retail",task)
        self.assertNotIn("secret",ticket)
        self.assertIn("Need help",ticket)

    def test_ticket_stop(self):
        from tau2.data_model.message import AssistantMessage, ToolCall
        agent=self.g.TicketAgent(tools=self.g.catalog("no_user")[1], domain_policy="public",
                                task=SimpleNamespace(ticket="Ticket text only"), llm="mock")
        state=agent.get_init_state()
        self.assertNotIn("Ticket text only",agent.system_prompt)
        self.assertFalse(state.messages)
        self.assertEqual(agent.model_input(state)[1].role,"user")
        self.assertIn("Ticket text only",agent.model_input(state)[1].content)
        call = ToolCall(id="stop", name="done", arguments={"report":"confirmation"})
        msg = AssistantMessage(role="assistant", tool_calls=[call])
        from unittest.mock import patch
        agent.dispatch = self.g.Dispatch("airline",set(),[])
        with patch.object(self.g,"generate",return_value=msg) as invoke:
            result,state=agent.generate_next_message(None,state)
            self.assertEqual(invoke.call_args.kwargs["tool_choice"],"required")
            self.assertEqual([x.role for x in invoke.call_args.kwargs["messages"]],["system","user"])
            self.assertEqual([x.role for x in state.messages],["assistant"])
        self.assertTrue(self.g.TicketAgent.is_stop(result))
        self.assertIn("confirmation",result.content)

    def test_tool_visibility(self):
        dual, ticket = [self.g.catalog(m) for m in self.g.MODES]
        public = {t.name for t in dual[1]}
        private = {t.name for t in ticket[1]}
        self.assertEqual((len(public),len(private)), (43,74))
        self.assertNotIn("telecom__toggle_roaming",public)
        self.assertIn("telecom__toggle_roaming",private)
        self.assertNotIn("done",public)
        self.assertTrue(public < private)


if __name__=="__main__":
    unittest.main()
