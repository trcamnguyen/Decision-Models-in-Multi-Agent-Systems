from routerlab.apibank import skill_refinement as ref
import pytest
from report_apibank_skill_trial import ReplayPrefix


def test_answer_only_quoting():
    broken = "[Finish(answer='It's the patient's entry.')]"
    assert ref.parse(ref.quote_finish(broken))==("Finish",{"answer":"It's the patient's entry."})
    for text in ("[Remove(name='O'Neil')]", "[Finish(answer='ok')][Other(x='a')]", "[Finish(answer='ok')]"):
        assert ref.quote_finish(text)==text


def test_dependency_requires_matching_observation_and_single_failure():
    def event(name):
        return dict(name=name,arguments={"value":4.5},exception="unknown")
    observation=dict(name="Evaluate",output={"value":4.5},exception=None)
    attempt=event("Lookup")
    for history in ([attempt], [attempt,attempt,observation], [event("Delete"),observation],
                    [attempt,dict(observation,output={"value":2.5})]):
        assert ref.dependency(dict(history=history)) is None
    assert ref.dependency(dict(history=[attempt,observation]))==("Lookup",{"value":4.5})


def test_review_uses_public_evidence():
    task=dict(history=[], user=["on the first Monday"], tools=[
        dict(name="Lookup",input_parameters={"date":{}})])
    assert ref.review_fields(task,"Lookup",{"date":"Monday"})==[]
    assert ref.review_fields(task,"Lookup",{"date":"2022-01-01"})==["date"]


def test_offline_replay_cannot_switch_parents_after_outputs_diverge():
    def event(n,reply):
        payload={"n":n}
        return dict(kind="router",payload=payload,response=reply,
                    key=ref.episode.fingerprint(["router","url",payload]))
    client=ReplayPrefix({"a":[event(1,"x"),event(2,"a")],"b":[event(1,"y"),event(3,"b")]})
    assert client.request("router","url",{"n":1})=="x"
    with pytest.raises(ValueError,match="Unobserved branch"):
        client.request("router","url",{"n":3})
