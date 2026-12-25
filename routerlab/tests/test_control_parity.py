"""No external requests. Exercise actual AutoGen and the ToolSandbox native bridge."""
import json
from pathlib import Path
import socket
import sys
from unittest.mock import patch

import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import control_toolsandbox as ts
import control_ts_skill as skill
from audit_sandbox_v2 import N
from routerlab.toolsandbox.native_cli import _prepare
from ts_etp11 import assess


@pytest.fixture(autouse=True,scope="module")
def offline():
    original=socket.socket.connect
    def guard(sock,address):
        if not isinstance(address,tuple) or address[0] not in ("127.0.0.1","::1"):
            raise AssertionError("External network disabled")
        return original(sock,address)
    with patch.object(socket.socket,"connect",guard),patch.dict("os.environ",OPENROUTER_API_KEY="fixture"):
        yield


@pytest.fixture(scope="module")
def scenarios(offline):
    return _prepare(ts.check(),N/"manifests/train.json",None,offline=True)[0]


class MockChat:
    def __init__(self,choices=()):
        self.bodies=[]
        self.progress=0
        self.choices=iter(choices)

    def __call__(self,url,body,headers,timeout):
        self.bodies.append(body)
        worker=body["model"]==ts.WORKER
        assert body["reasoning"]=={"enabled":False} and body["temperature"]==0
        if worker:
            assert body["provider"]["only"]==["primeintellect/flex"]
            assert body["max_tokens"]==512
            text="Offline evidence"
        elif body["max_tokens"]==1024:
            assert body["response_format"]=={"type":"json_object"}
            state=json.loads(body["messages"][1]["content"])
            assert "task_id" not in state and "gold" not in state
            if "handbook" in state:
                key=next(iter(state["handbook"]["answer"]["skills"]))
                text=json.dumps(dict(mode="answer",weights={key:1},instruction="Report"))
            else:
                text=json.dumps(dict(choice=next(self.choices),instruction="Report"))
        elif body.get("response_format"):
            text=json.dumps({k:dict(reason="fixture",answer=v) for k,v in dict(
                 is_request_satisfied=bool(self.progress),is_progress_being_made=True,is_in_loop=False,
                 next_speaker="outcome_verifier",instruction_or_question="Report").items()})
            self.progress+=1
        else:
            text="Plan or final answer."
        return dict(id="fake-"+str(len(self.bodies)),model=body["model"],created=0,object="chat.completion",
            provider="PrimeIntellect" if worker else "Test",usage=dict(prompt_tokens=5,completion_tokens=3,
            total_tokens=8,cost=.00001),choices=[dict(index=0,finish_reason="stop",
            message=dict(role="assistant",content=text))])


def test_real_autogen(scenarios):
    fake=MockChat()
    ctx=ts.context(ts.MAG,"get_wifi")
    (trace,e),ledger,replies=ts.execute(ctx,scenarios,fake,offline=True)
    assert trace["executor_steps"]==1 and trace["finalization"]["response_emitted"]
    assert fake.progress==2 and len(replies)==len(ledger.attempts)==len(fake.bodies)
    assert {a["role"] for a in ledger.attempts}=={"expert","orchestrator"}
    assert {b["model"] for b in fake.bodies}=={ts.MODEL,ts.WORKER}
    assert all(b["max_tokens"]==2048 for b in fake.bodies if b["model"]==ts.MODEL)
    assess(trace,e["metrics"])


def test_pair(scenarios):
    uid=sorted(ts.splits()["train"])[0]
    ctx=ts.context(ts.SKILL,uid,"explore")
    saved={}
    fake=MockChat(["verify__"+skill.VERIFIER,"answer__"+skill.VERIFIER])
    (trace,e),_,_=ts.execute(ctx,scenarios,fake,offline=True,snapshots=saved)
    assert trace["executor_steps"]==2 and trace["tool_calls"]==0
    assert all("tools" not in b for b in fake.bodies)
    assert set(saved)=={"verify","answer"}
    alt=MockChat()
    (branch,ev),ledger,_=ts.execute(dict(ctx,variant="answer"),scenarios,alt,
                                 offline=True,prefix=saved["answer"])
    assert len(ledger.attempts)==1 and branch["trajectory"][0]["replayed"]
    assert branch["trajectory"][1]["role"]==skill.TRANSACTION
    assert branch["trajectory"][1]["instruction"]==trace["trajectory"][1]["instruction"]
    assert branch["dialogue"]==trace["dialogue"]


def test_splits():
    with pytest.raises(ValueError):
        ts.context(ts.SKILL,"get_wifi","explore")
    assert ts.config()["models"]["user"]==ts.systems.native_config()["models"]["user"]
    assert ts.systems.native_config()["models"]["orchestrator"]["checkpoint"]!=ts.MODEL


def test_shared_learning_and_selection(scenarios,tmp_path):
    import control_ts_learning as adapt
    from test_bank_controls import Fake
    from types import SimpleNamespace
    from skillorchestra.core.traces import ExecutionStep, ExecutionTrace, ExplorationBundle
    rows=[]
    for uid in sorted(ts.splits()["train"]):
        traces=[]
        for mode,roles in skill.ROLES.items():
            for i,role in enumerate(roles):
                aid=mode+"__"+role
                step=ExecutionStep(step_idx=0,mode=mode,agent_id=aid,model_name=ts.WORKER,
                    input_text="request",output_text="action",observation="seen",prompt_tokens=80,
                    completion_tokens=10,cost_usd=.00001,metadata={"replayed":False})
                traces.append(ExecutionTrace(query_id=uid,query="task",steps=[step],final_answer="done",
                    task_success=i==0,varied_mode=mode,varied_agent_id=aid,metadata={"pivot":0}))
        rows.append(ExplorationBundle(query_id=uid,query="task",trajectories=traces))
    fake=Fake()
    client=adapt.Client(fake)
    book=adapt.fit(rows,client)
    assert book.num_skills==8 and client.ledger.end and len(book.agent_profiles)==8
    assert all(a["role"]=="learner" and a["actual"]==ts.MODEL for a in client.ledger.attempts)
    assert all("API-Bank stages" not in e["payload"]["messages"][0]["content"] for e in client.events)
    with pytest.raises(ValueError):
        adapt.validate(book,"main")
    seen=[]
    def validation(ctx,scenarios,send,**kwargs):
        assert ctx["phase"]=="select"
        seen.append(ctx["task"])
        return (({},{"metrics":{"similarity":1.0}}),SimpleNamespace(attempts=[]),[])
    with patch.object(ts,"execute",validation):
        selected,scores,results=adapt.select(book,{},fake,offline=True)
    assert set(seen)==ts.splits()["validation"] and len(results)==len(scores)*13
    adapt.validate(selected,"main")
    selected.save(tmp_path/"book.json")
    reloaded=adapt.learn.SkillHandbook.load(tmp_path/"book.json")
    adapt.validate(reloaded,"main")
    ctx=ts.context(ts.SKILL,"get_wifi")
    result,ledger,_=ts.execute(ctx,scenarios,MockChat(),book=reloaded,offline=True)
    trace,ev=result
    assert trace["coordination"][0]["worker"]==skill.TRANSACTION
    assert trace["coordination"][0]["scores"] and trace["finalization"]["response_emitted"]
    assert [a["role"] for a in ledger.attempts]==["orchestrator","expert"]
    assess(trace,ev["metrics"])
    assert adapt.learn.MODES is ts.bank.so.MODES
    assert len(scores)>=2
    entry=skill.catalog(selected,["answer"])["answer"]
    assert skill.policy.choose(entry,{next(iter(entry["skills"])):1})[0]==skill.TRANSACTION
    selected.learning_stats["selected_sha"]="wrong"
    with pytest.raises(ValueError):
        adapt.validate(selected,"main")


def test_provider_and_model_guard():
    ctx=ts.context(ts.MAG,"get_wifi")
    ledger=ts.Ledger(ctx)
    def wrong_provider(*args):
        return dict(model=ts.WORKER,provider="other",id="reply",usage={"cost":0})
    wire=ts.ControlWire(ledger,wrong_provider)
    payload=ts.bank.so.chat(ts.WORKER,"Test",{})
    with pytest.raises(ValueError,match="provider"):
        wire(ts.CHAT,payload,{},30,role="worker")
    assert ledger.failed
    with pytest.raises(ValueError,match="drift"):
        wire(ts.CHAT,dict(payload,model="google/gemini-3.8-flash"),{},30,role="orchestrator")
    assert len(ledger.attempts)==1


def test_wire_matches_actual_bank_request():
    for method,kind,role in [(ts.MAG,"orchestrator","orchestrator"),(ts.SKILL,"orchestrator","orchestrator"),
                             (ts.SKILL,"learner","learner"),(ts.MAG,"proposer","worker")]:
        captured=[]
        def sender(url,body,auth,timeout):
            captured.append((url,body,timeout))
            return dict(model=body["model"],provider="PrimeIntellect",id="sample",usage={"cost":0})
        payload=ts.bank.so.chat(ts.WORKER if role=="worker" else ts.MODEL,"Test",{},
            {"learner":4096,"worker":512,"orchestrator":ts.CAP[method]}[role])
        ts.bank.Client(ts.bank.make_context(method,"L1-000"),sender).request(kind,ts.CHAT,payload)
        ts.ControlWire(ts.Ledger(ts.context(method,"get_wifi")),sender)(ts.CHAT,payload,{},180,role=role)
        assert captured[0]==captured[1]


def test_cap_7_and_simulator(scenarios):
    ctx=ts.context(ts.MAG,"get_wifi")
    fake=MockChat()
    wire=ts.ControlWire(ts.Ledger(ctx),fake)
    episode=ts.Episode(ctx,scenarios,wire)
    episode.base_calls=0
    episode.events=[{}]*7
    assert episode._execute(skill.DEVICE,{"name":"get_wifi_status","arguments":{}})=={"error":"dispatch_tool_budget"}
    episode.model("worker",[{"role":"user","content":"status"}],tools=[{"type":"function"}])
    assert "tools" not in fake.bodies[-1]
    calls=[]
    def user(url,body,auth,timeout):
        calls.append(body)
        return dict(id="user",model=ts.WORKER,object="chat.completion",created=1,
            usage=dict(prompt_tokens=3,completion_tokens=2,total_tokens=5,cost=.00001),
            choices=[dict(index=0,finish_reason="tool_calls",message=dict(role="assistant",content=None,
                tool_calls=[dict(id="end",type="function",function=dict(name="end_conversation",arguments="{}"))]))])
    wire.send=user
    episode.events=[]
    with pytest.raises(ts.bridge.EpisodeLimit,match="user_end"):
        episode._execute(skill.CLARIFIER,{"name":"ask_user","arguments":{"question":"Which one?"}})
    assert episode.conversation.ended and wire.ledger.attempts[-1]["role"]=="simulator"
    assert calls[0]["max_tokens"]==512 and "provider" not in calls[0]


def test_prefix_preserves_real_tool_effect(scenarios):
    import control_ts_learning as learn
    class WifiChat(MockChat):
        def __call__(self,url,body,headers,timeout):
            reply=super().__call__(url,body,headers,timeout)
            if body.get("tools") and body["messages"][-1]["role"]=="user":
                assert "set_wifi_status" in [x["function"]["name"] for x in body["tools"]]
                call=dict(type="function",id="switch",function=dict(name="set_wifi_status",
                    arguments=json.dumps({"on":False})))
                reply["choices"][0].update(finish_reason="tool_calls",
                                          message=dict(role="assistant",content=None,tool_calls=[call]))
            return reply
    fake=WifiChat(["act__"+skill.DEVICE,"answer__"+skill.VERIFIER])
    bundle,results=learn.explore("wifi_off",scenarios,fake,offline=True)
    assert len(bundle.trajectories)==2
    assert set(results)=={"base","answer"}
    first,branch=(results[key][0][0] for key in ("base","answer"))
    assert first["tool_events"]==branch["tool_events"] and len(first["tool_events"])==1
    assert not first["tool_events"][0]["error"] and first["tool_events"][0]["mutation"]
    assert len(results["answer"][1].attempts)==1
    for (trace,ev),_,_ in results.values():
        assert assess(trace,ev["metrics"])["automatic"]==1
