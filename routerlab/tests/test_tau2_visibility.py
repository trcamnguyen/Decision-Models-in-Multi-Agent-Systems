import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import run_tau2_visibility as runner
from run_tau2_visibility import core, pilot, s, visibility


class TestVisibility(unittest.TestCase):
    def test_runner_bindings(self):
        original = core.attach
        def build(job):
            obj=SimpleNamespace(agent=SimpleNamespace(llm="mock", llm_args={},dispatch=core.d.Dispatch("retail",set(),[])),
                                step_count=0,max_steps=150,step=lambda:None)
            obj=pilot.v3.attach(obj,s.bundles("dual"))
            self.assertEqual(obj.agent.revision_mode,"prerequisite")
            self.assertIs(core.attach, original)
            return obj.agent.adapter
        with patch.object(core.base,"build_decision_adapter",return_value=(None,"mock")), patch.object(pilot.ref,"play",build):
            self.assertEqual(runner.play("repeat",None),"mock")
            self.assertIsInstance(runner.play("delivery",None),visibility.RouteAdapter)
        self.assertIs(pilot.core,core)

    def test_visibility_preserves_choice(self):
        adapter = visibility.RouteAdapter(SimpleNamespace(decide=lambda _: "STOP"))
        for tool,changed in (("retail__get_order_details",False),("retail__cancel_pending_order",True)):
            state = {"public_events":[{"source":"assistant","calls":[{"name":tool}]},{"source":"tool"}]}
            self.assertEqual(adapter.decide(state),"STOP")
            self.assertEqual("delivery" in state,changed)
        user={"public_events":[{"source":"user"}]}
        self.assertEqual(adapter.decide(user),"STOP")
        self.assertNotIn("delivery",user)


if __name__=="__main__":
    unittest.main()
