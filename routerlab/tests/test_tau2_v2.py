import sys
from pathlib import Path
import json
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import run_tau2_global_v2 as run
from run_tau2_global_v2 import ev, v2, d, s
from tau2.data_model.message import AssistantMessage, UserMessage, ToolMessage, ToolCall


def call(name,idx):
    return AssistantMessage(role="assistant",tool_calls=[ToolCall(name=name,id=str(idx),arguments={},requestor="assistant")])


class V2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bundle=s.bundles("dual")
        cls.profiles=v2.profiles(cls.bundle)

    def agent(self,arm):
        a=v2.EvidenceAgent(tools=self.bundle[1],domain_policy=self.bundle[0],llm="mock")
        a.profiles=self.profiles
        a.routes=[]
        a.owners={}
        a.adapter=a.continue_adapter=object()
        a.arm=arm
        a.dispatch=d.Dispatch("telecom",set(),[])
        return a

    def test_protocol(self):
        self.assertEqual(len(run.WIDE),12)
        for domain in d.DOMAINS:
            self.assertEqual({t.name for t in self.profiles[domain+"_union"][1]},
                             {t.name for t in self.bundle[1] if t.name.startswith(domain+"__")})
        self.assertEqual(len(s.read(run.v1.LOCK)["scores"]),54)
        self.assertEqual(s.digest(run.v1.LOCK),run.v1.LOCK_HASH)

    def test_hidden(self):
        with self.assertRaises(ValueError):
            ev.events([dict(role="tool",requestor="user",content="private")],{})
        with self.assertRaises(ValueError):
            ev.events([dict(role="user",tool_calls=[{}])],{})
        with self.assertRaises(ValueError):
            ev.events([call("retail__get_order_details",0)],{})

    def test_sharing(self):
        for arm in v2.ARMS:
            a=self.agent(arm)
            state=a.get_init_state([AssistantMessage(role="assistant",content="Hello")])
            replies=[call("telecom__get_data_usage",1),AssistantMessage(role="assistant",content="Check your phone")]
            roles=["telecom_account","CONTINUE" if arm=="union" else "telecom_mobile","STOP"]
            with patch.object(d,"decide",side_effect=[dict(choice=r,metadata={}) for r in roles]),patch.object(v2,"generate",side_effect=replies) as model:
                _,state=a.generate_next_message(UserMessage(role="user",content="Data issue"),state)
                _,state=a.generate_next_message(ToolMessage(role="tool",requestor="assistant",id="1",content='{"line_id":"PRIVATE_LINE"}'),state)
                sent=model.call_args.kwargs["messages"]
                self.assertEqual("PRIVATE_LINE" in str(sent),arm!="local")
                self.assertEqual(len(sent),3 if arm=="local" else 5)
                self.assertEqual(a.routes[-1]["role"],"telecom_union" if arm=="union" else "telecom_mobile")
                reply,state=a.generate_next_message(UserMessage(role="user",content="ok"),state)
                self.assertTrue(a.is_stop(reply))
                self.assertEqual(model.call_count,2)

    def test_retain(self):
        r=[dict(span=2,role="telecom_account")]
        o=[dict(kind="read",at=4,tool="get_details_by_id",source="telecom_account")]
        self.assertTrue(v2.can_keep(r,o,4))
        self.assertFalse(v2.can_keep(r,o,5))
        self.assertFalse(v2.can_keep(r,[dict(o[0],kind="error")],4))
        r[0]["span"]=3
        self.assertFalse(v2.can_keep(r,o,4))

    @unittest.skipUnless((run.v1.OUT/"dual").exists(), "Requires archived V1 traces")
    def test_replay(self):
        for f in (run.v1.OUT/"dual").glob("*/trajectory.json"):
            tr=s.read(f)
            h=[m for m in tr["simulation"]["messages"] if not (m["role"]=="tool" and m["requestor"]!="assistant" or m["role"]=="user" and m.get("tool_calls"))]
            obs,_=ev.events(h,{})
            self.assertEqual(len(obs),len(tr["dispatches"]))


if __name__=="__main__":
    unittest.main()
