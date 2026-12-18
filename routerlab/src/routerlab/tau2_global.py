"""Global Single. Catalog and conversion boundary for English tau2 text episodes."""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json

from tau2.agent.llm_agent import LLMAgent, LLMSoloAgent, AGENT_SOLO_INSTRUCTION
from tau2.data_model.message import UserMessage, MultiToolMessage
from tau2.environment.tool import as_tool
from tau2.utils.llm_utils import generate
from tau2.registry import registry
from tau2.runner.build import agent_domain_policy
from tau2.user.user_simulator import DummyUser

DOMAINS = ("airline", "retail", "telecom")
MODES = ("dual", "no_user")
INTRO = """You serve all three services. Infer the service from the request and apply
only its policy. Tool names use the service prefix and two underscores. For
example, a policy's get_user_details in retail means retail__get_user_details.
Use the exact names in the tool list. Work on one service per case."""
TICKET_RULES = """There is no live customer. Read the ticket as the customer's request.
For airline and retail only, specifics and limits on the ticket replace interactive
confirmation for precisely the requested changes. Do not infer consent for anything
else. If additional decisions are needed, describe what is missing. Call done with
a final report including any requested information after finishing. Do not chat."""


def done(report: str = "") -> str:
    """Finish the ticket and provide the final report to the customer.

    Args:
        report: Resolution or requested information.
    """
    return "###STOP###"


def catalog(mode):
    if mode not in MODES:
        raise ValueError(mode)
    policies = [INTRO]
    tools = []
    for dom in DOMAINS:
        solo = mode == "no_user" and dom == "telecom"
        env = registry.get_env_constructor(dom)(solo_mode=solo)
        policies.append(f"<{dom}>\n{agent_domain_policy(env)}\n</{dom}>")
        native = list(env.get_tools())
        if solo:
            native.extend(env.get_user_tools())
        tools.extend(tool.model_copy(update={"name": dom + "__" + tool.name})
                     for tool in sorted(native, key=lambda x: x.name))
    if mode == "no_user":
        policies.append(TICKET_RULES)
        tools.append(as_tool(done))
    names = [t.openai_schema["function"]["name"] for t in tools]
    if names != [t.name for t in tools] or len(set(names)) != len(names):
        raise RuntimeError("Tool schema collision")
    return "\n\n".join(policies), tools


def signature(bundle):
    policy, tools = bundle
    return sha256(json.dumps([policy, [t.openai_schema for t in tools]],
                             sort_keys=True).encode()).hexdigest()


def ticket_for(dom, task):
    if dom == "telecom":
        if not task.ticket:
            raise ValueError("Missing native ticket")
        return task.ticket
    fields = task.user_scenario.instructions
    keys = ("reason_for_call", "known_info", "unknown_info", "task_instructions")
    if not getattr(fields, "reason_for_call", None):
        raise ValueError("Incomplete customer request")
    return "\n".join(f"{k}: {getattr(fields, k)}" for k in keys
                     if getattr(fields, k, None) not in (None, "", "."))


@dataclass
class Dispatch:
    domain: str
    allowed: set[str]
    log: list

    def decode(self, message):
        # Only the environment sees native names. The model's own history keeps
        # its original choices, including all invalid attempts.
        calls = []
        for call in message.tool_calls or []:
            dom, sep, name = call.name.partition("__")
            valid = dom == self.domain and sep and name in self.allowed
            status = "ok" if valid else ("wrong_domain" if dom in DOMAINS and dom != self.domain
                                        else "invalid")
            self.log.append(dict(name=call.name, status=status, id=call.id))
            calls.append(call.model_copy(update={"name": name if valid else "unavailable__" + call.name}))
        return message.model_copy(update={"tool_calls": calls}) if calls else message


class GlobalAgent(LLMAgent):
    def generate_next_message(self, message, state):
        answer, state = super().generate_next_message(message, state)
        return self.dispatch.decode(answer), state


class TicketAgent(LLMSoloAgent):
    ticket_choice = "required"

    @property
    def system_prompt(self):
        instructions = AGENT_SOLO_INSTRUCTION.format(stop_function_name="done")
        return f"<instructions>\n{instructions}\n</instructions>\n<policy>\n{self.domain_policy}\n</policy>"

    def model_input(self, state):
        # Qwen requires a role=user query. This is a static task input in the
        # model context only. It is not a turn or tool action in the simulation.
        query=UserMessage(role="user", content=f"<ticket>\n{self.task.ticket}\n</ticket>")
        return state.system_messages + [query] + state.messages

    def add_stop_tool(self):
        # Catalog already includes a single shared done(report) tool.
        if not any(t.name == "done" for t in self.tools):
            raise ValueError("Missing done")

    @classmethod
    def check_valid_task(cls, task):
        return bool(task.ticket)

    def _check_if_stop_toolcall(self, message):
        if len(message.tool_calls) == 1 and message.tool_calls[0].name == "done":
            report = message.tool_calls[0].arguments.get("report") or ""
            message.content = (str(report) + "\n" + self.STOP_TOKEN).strip()
            message.tool_calls = None
        return message

    @classmethod
    def is_stop(cls, message):
        return not message.tool_calls and super().is_stop(message)

    def generate_next_message(self, message, state):
        if isinstance(message, UserMessage):
            raise ValueError("No live users in ticket mode")
        if isinstance(message, MultiToolMessage):
            state.messages.extend(message.tool_messages)
        elif message is not None:
            state.messages.append(message)
        answer=generate(model=self.llm, tools=self.tools, messages=self.model_input(state),
                        tool_choice=self.ticket_choice, call_name="agent_solo_response", **self.llm_args)
        if answer.is_tool_call():
            answer=self._check_if_stop_toolcall(answer)
        # An ordinary text reply triggers the stock solo AGENT_ERROR.
        state.messages.append(answer)
        return self.dispatch.decode(answer), state


def attach(obj, dom, mode, bundle):
    policy, tools = bundle
    env = obj.environment
    allowed = {t.name for t in env.get_tools()}
    args = dict(tools=list(tools), domain_policy=policy,
                llm=obj.agent.llm, llm_args=obj.agent.llm_args)
    if mode == "no_user":
        if dom == "telecom":
            if not obj.solo_mode:
                raise ValueError("Telecom must use native solo environment")
            allowed.update(t.name for t in env.get_user_tools())
        else:
            env.set_solo_mode(True)
            obj.solo_mode = True
            obj.user = DummyUser()
        from types import SimpleNamespace
        obj.agent = TicketAgent(task=SimpleNamespace(ticket=ticket_for(dom, obj.task)), **args)
    else:
        obj.agent = GlobalAgent(**args)
    exposed = {t.name.split("__",1)[1] for t in tools if t.name.startswith(dom + "__")}
    if allowed != exposed:
        raise RuntimeError("Tool inventory mismatch")
    obj.agent.dispatch = Dispatch(dom, allowed, [])
    obj._validate_mode_compatibility()
    return obj
