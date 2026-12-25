import json

import pytest

from routerlab.toolsandbox import native_bridge, native_skills


def call(name, **arguments):
    return {"id": "call_1", "name": name, "arguments": arguments}


def response(text="", calls=()):
    return {
        "text": text, "tool_calls": list(calls), "finish_reason": "stop",
        "assistant_message": {"role": "assistant", "content": text},
        "usage": {"input_tokens": 2, "output_tokens": 1, "cost_usd": 0.01},
    }


class FakeEnvironment:
    def __init__(self, scenarios, name):
        self.messages = [{"role": "user", "content": "Find my contact."}]
        self.categories = ()

    def dialogue(self):
        return list(self.messages)

    def available_tools(self, role):
        return {"search_contacts": None} if role == "personal_context_retriever" else {}

    def tool_schemas(self, role):
        return [native_bridge.ASK_USER] if self.available_tools(role) else []

    def execute_tool_calls(self, role, calls, *, start_index):
        return [{"event_id": f"tool-{start_index + 1}", "tool": calls[0]["name"], "result": "Contact A"}]

    def add_agent_message(self, content):
        self.messages.append({"role": "assistant", "content": content})


class FakeClient:
    def __init__(self, responses):
        self.responses = iter(responses)

    def call(self, messages, **kwargs):
        return next(self.responses)


def new_episode(monkeypatch, router, worker):
    monkeypatch.setattr(native_bridge, "OfficialEnvironment", FakeEnvironment)
    return native_bridge.NativeEpisode("sample", {}, {
        "budget": {"dispatches": 4, "tool_calls": 2, "user_turns": 2, "wall_seconds": 60},
        "skillorchestra": {"lambda_cost": 0.1},
    }, {"orchestrator": FakeClient(router), "worker": FakeClient(worker)})


def test_skillorchestra_routes_and_emits_only_its_final_message(monkeypatch):
    episode = new_episode(monkeypatch, [
        response(calls=[call("search", worker="personal_context_retriever", instruction="Find the contact")]),
        response(calls=[call("answer", worker="outcome_verifier", instruction="Answer the user")]),
    ], [response(calls=[call("search_contacts")]), response("The contact is A."), response("I found Contact A.")])
    assert native_skills.run(episode, None) == "policy_stop"
    assert [step["mode"] for step in episode.dispatches] == ["search", "answer"]
    assert episode.environment.dialogue()[-1] == {"role": "assistant", "content": "I found Contact A."}
    assert len(episode.environment.dialogue()) == 2
    assert len(episode.events) == 1
    assert episode.usage["orchestrator"]["input_tokens"] == 4


def test_magentic_one_runs_the_upstream_ledger_loop(monkeypatch):
    pytest.importorskip("autogen_agentchat")
    from routerlab.toolsandbox import native_magentic

    def ledger(done):
        values = {
            "is_request_satisfied": done, "is_in_loop": False, "is_progress_being_made": True,
            "next_speaker": "personal_context_retriever", "instruction_or_question": "Look for the contact",
        }
        return response(json.dumps({key: {"reason": "test", "answer": value} for key, value in values.items()}))

    episode = new_episode(monkeypatch, [response("Facts"), response("Plan"), ledger(False), ledger(True),
                                        response("I found Contact A.")],
                          [response(calls=[call("search_contacts")]), response("Contact A was found.")])
    assert native_magentic.run(episode) == "policy_stop"
    assert len(episode.dispatches) == 1
    assert episode.dispatches[0]["instruction"] == "Look for the contact"
    assert episode.final_answer == "I found Contact A."
    assert len(episode.events) == 1
    assert episode.usage["orchestrator"]["output_tokens"] == 5
