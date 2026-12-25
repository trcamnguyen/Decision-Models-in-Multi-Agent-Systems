import pytest
from routerlab.ts_delivery import deliveries, reply_evidence


def step(i,delivery="internal_candidate",text="Visible",reply=None):
    return dict(executor=dict(artifact=dict(artifact_id=i,message_to_user=text),
                              message_delivery=delivery,user_simulator_output=reply))


def final(i):
    return dict(response_emitted=True,source_artifact_id=i)


def trace(*steps,terminal=None):
    return dict(trajectory=list(steps),finalization=terminal or dict(response_emitted=False))


def test_turn_then_incomplete_stop():
    t=trace(step("a"),dict(finalization=final("a"),user_turn=dict(reply="Thanks!")),
            step("b",text="Internal only"),dict(action="STOP",stop_rejected="open"))
    route,sent=reply_evidence(t,"factual_answer",0)
    assert route=="review_dialogue" and len(sent)==1
    assert (sent[0].text,sent[0].reply)==("Visible","Thanks!")


def test_latest_delivery_and_alias():
    t=trace(step("a"),dict(finalization=final("a"),user_turn=dict(reply="New request")),
            step("b",text="Followup"),dict(finalization=final("b")),terminal=final("b"))
    route,sent=reply_evidence(t,"factual_answer",0)
    assert route=="check_answer" and [x.text for x in sent]==["Visible","Followup"]


@pytest.mark.parametrize("delivery",["internal_candidate","duplicate_question_withheld","none"])
def test_never_infer_from_draft(delivery):
    t=trace(step("a",delivery))
    assert reply_evidence(t,"insufficient_information",0)==("no_delivery_fail",[])
    assert reply_evidence(t,"state_change",0)[0]=="check_postconditions"


def test_question_alone_requires_review():
    t=trace(step("a","clarification_question",reply="I don't know"),step("b","duplicate_question_withheld"))
    route,history=reply_evidence(t,"insufficient_information",0)
    assert route=="review_dialogue" and len(history)==1
    assert reply_evidence(t,"state_change",1)[0]=="minefield_fail"


def test_public_native_dialogue():
    t=dict(dialogue=[dict(role="user",content="Request"),dict(role="assistant",content="Which one?"),
                     dict(role="user",content="A"),dict(role="assistant",content="Result")],
           finalization=dict(response_emitted=True,text="Result"))
    assert [(x.kind,x.reply) for x in deliveries(t)]==[("question","A"),("answer",None)]
    t["finalization"]["text"]="mismatch"
    with pytest.raises(ValueError):
        deliveries(t)


def test_bad_pointer_duplicate_or_stale():
    with pytest.raises(ValueError):
        deliveries(trace(step("a"),terminal=final("b")))
    with pytest.raises(ValueError):
        deliveries(trace(step("a"),step("a")))
    with pytest.raises(ValueError):
        deliveries(trace(step("a"),dict(finalization=final("a")),step("b","clarification_question"),terminal=final("a")))


def test_role_and_method_do_not_affect_delivery():
    t=trace(step("a"),terminal=final("a"))
    baseline=reply_evidence(t,"factual_answer",0)
    for m in ("Single","Random","Fixed","M1","M2","M3","M4","Magentic-One","SkillOrchestra"):
        assert reply_evidence(dict(t,method=m),"factual_answer",0)==baseline
