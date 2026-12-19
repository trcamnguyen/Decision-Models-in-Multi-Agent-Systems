"""Bounded chat-model choice interface for API-Bank and τ² when no native decision endpoint exists."""
import json
import time

from ..contracts import ModelUsage
from ..decision_models import AdapterDecision


class ChatChoice:
    def __init__(self, client, contract, deadline, timeout=45, max_tokens=256):
        self.client = client
        self.contract = contract
        self.deadline = deadline
        self.timeout = timeout
        self.max_tokens = max_tokens

    def decide(self, state):
        if self.deadline <= time.monotonic():
            raise TimeoutError("Router deadline exceeded")
        answer = self.client.call([
            dict(role="system",content=self.contract.instructions +
                 ' Choose one option. Return only JSON {"action":"OPTION_ID"}.'),
            dict(role="user",content=json.dumps(dict(options=self.contract.options,state=state),
                                                ensure_ascii=False))],
            deadline=self.deadline, timeout=self.timeout, max_tokens=self.max_tokens)
        usage = ModelUsage(**answer["usage"])
        try:
            choice = json.loads(answer["text"])["action"]
        except (TypeError, KeyError, ValueError):
            choice = None
        valid = isinstance(choice,str) and choice in dict(self.contract.options)
        raw = dict(answer, model=answer.get("resolved_model"),
                   usage=dict(answer["usage"],cost=usage.cost_usd))
        return AdapterDecision(choice if valid else None,None,None,usage,raw,dict(refusal=not valid))


def chat_factory(deadline):
    """Use as Client(meter, chat_client, factory=chat_factory(deadline))."""
    def build(client, *, contract):
        return None, ChatChoice(client,contract,deadline)
    return build
