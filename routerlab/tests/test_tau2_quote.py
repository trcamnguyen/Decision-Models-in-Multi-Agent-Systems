import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from run_tau2_quote import agent,core,q,s
from tau2.data_model.message import UserMessage,AssistantMessage


class TestQuote(unittest.TestCase):
    def check_case(self,gate,verdict):
        obj=SimpleNamespace(agent=SimpleNamespace(llm="mock",llm_args={},dispatch=core.d.Dispatch("retail",set(),[])),
                            step_count=0,max_steps=150)
        reply=[]
        def step():
            answer,_=obj.agent.generate_next_message(UserMessage(role="user",content="Total?"),state)
            reply.append(answer.content)
            obj.step_count+=1
        obj.step=step
        with patch.object(core.base,"build_decision_adapter",return_value=(None,None)):
            agent.attach(obj,s.bundles("dual"))
        state=obj.agent.get_init_state([AssistantMessage(role="assistant",content="Hi")])
        outputs=[AssistantMessage(role="assistant",content=x) for x in ("$10","$20")]
        with patch.object(core.d,"decide",side_effect=[dict(choice=x,metadata={}) for x in ["retail_executor",gate]]), \
             patch.object(core.base,"generate",side_effect=outputs), \
             patch.object(q,"price_review",return_value=SimpleNamespace(content='{"verdict":"'+verdict+'","feedback":"two units"}',
                                                                       model_dump=lambda **kw:{})) as review:
            for _ in range(1+(gate=="ESCALATE")+(verdict=="REVISE")):
                obj.step()
        self.assertEqual(review.call_count,int(gate=="ESCALATE"))
        self.assertEqual(reply,["$20" if verdict=="REVISE" else "$10"])
        self.assertEqual(len(state.messages),3)
        self.assertNotIn("two units",str(state.messages))
        self.assertNotIn("PRIVATE",str(state.messages))
        self.assertEqual(len(obj.agent.routes),1)

    def test_pass(self):
        self.check_case("PASS","")

    def test_accept(self):
        self.check_case("ESCALATE","ACCEPT")

    def test_revise(self):
        self.check_case("ESCALATE","REVISE")


if __name__=="__main__":
    unittest.main()
