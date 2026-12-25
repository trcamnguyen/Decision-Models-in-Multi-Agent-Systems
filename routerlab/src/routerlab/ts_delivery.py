"""Post-hoc ToolSandbox delivery evidence. Never inspect policy, score or task identity."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Delivery:
    kind: str
    text: str
    reply: str | None
    step: int


def _text(value):
    if not isinstance(value,str) or not value.strip():
        raise ValueError("Missing delivered text")
    return value


def deliveries(trace):
    """Read only confirmed assistant -> user messages, in transmission order."""
    terminal = trace.get("finalization") or {}
    if "dialogue" in trace:
        # Native orchestration baselines record the public dialogue directly.
        result=[]
        dialogue=trace["dialogue"]
        for i,item in enumerate(dialogue):
            if item["role"]!="assistant":
                continue
            reply=None
            if i+1<len(dialogue) and dialogue[i+1]["role"]=="user":
                reply=_text(dialogue[i+1]["content"])
            kind="answer" if i==len(dialogue)-1 and terminal.get("response_emitted") else "question"
            result.append(Delivery(kind,_text(item["content"]),reply,i))
        if terminal.get("response_emitted") and (
            not result or result[-1].kind!="answer" or result[-1].text!=terminal.get("text")):
            raise ValueError("Native finalization disagrees with dialogue")
        return result

    artifacts={}
    sent=[]
    emitted=set()

    def emit(identifier,kind,reply,i):
        if not identifier or identifier not in artifacts or identifier in emitted:
            raise ValueError("Unresolved or duplicated delivery")
        emitted.add(identifier)
        if reply is not None:
            reply=_text(reply)
        sent.append(Delivery(kind,_text(artifacts[identifier].get("message_to_user")),reply,i))

    steps=trace["trajectory"]
    for i,s in enumerate(steps):
        executor=s.get("executor") or {}
        artifact=executor.get("artifact") or {}
        if artifact:
            key=artifact["artifact_id"]
            if not key or key in artifacts:
                raise ValueError("Ambiguous artifact ID")
            artifacts[key]=artifact
        if executor.get("message_delivery")=="clarification_question":
            emit(artifact.get("artifact_id"),"question",executor.get("user_simulator_output"),i)
        final=s.get("finalization") or {}
        if final.get("response_emitted"):
            emit(final.get("source_artifact_id"),"answer",(s.get("user_turn") or {}).get("reply"),i)
    if terminal.get("response_emitted"):
        key=terminal.get("source_artifact_id")
        if key not in emitted:
            emit(key,"answer",None,len(steps))
        elif not sent or sent[-1].kind!="answer" or steps[sent[-1].step]["finalization"]["source_artifact_id"]!=key:
            raise ValueError("Stale finalization")
    return sent


def reply_evidence(trace, group, minefield):
    """Return the last sent message and a task-independent scoring disposition.
    Never promote a question or an earlier answer to a pass based on transport alone.
    """
    sent=deliveries(trace)
    last=sent[-1] if sent else None
    if minefield>0:
        route="minefield_fail"
    elif group=="state_change":
        route="check_postconditions"
    elif not last:
        route="no_delivery_fail"
    elif last.reply is not None or last.kind=="question" or not trace["finalization"].get("response_emitted"):
        route="review_dialogue"
    else:
        route="check_answer"
    return route,sent
