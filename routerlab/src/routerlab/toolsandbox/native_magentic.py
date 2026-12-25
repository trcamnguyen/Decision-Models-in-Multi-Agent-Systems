"""Run the upstream AutoGen Magentic-One team against the ToolSandbox bridge."""

from __future__ import annotations

import asyncio
from typing import Any

from autogen_agentchat.agents import BaseChatAgent
from autogen_agentchat.base import Response
from autogen_agentchat.messages import TextMessage
from autogen_agentchat.teams import MagenticOneGroupChat
from autogen_core.models import AssistantMessage, ChatCompletionClient, CreateResult, RequestUsage, SystemMessage

from .native_bridge import EpisodeLimit, NativeEpisode


class LedgerClient(ChatCompletionClient):
    """Use RouterLab's measured provider client for AutoGen's text-only ledger calls."""

    model_info = {
        "vision": False, "function_calling": False, "json_output": True,
        "structured_output": False, "family": "unknown",
    }

    def __init__(self, episode: NativeEpisode):
        self.episode = episode

    @property
    def capabilities(self):
        return {key: self.model_info[key] for key in ("vision", "function_calling", "json_output")}

    async def create(self, messages, *, tools=(), json_output=None, **kwargs) -> CreateResult:
        if tools or any(not isinstance(message.content, str) for message in messages):
            raise ValueError("The Magentic-One ledger expects text-only requests")
        rows = []
        for message in messages:
            role = "system" if isinstance(message, SystemMessage) else (
                "assistant" if isinstance(message, AssistantMessage) else "user"
            )
            rows.append({"role": role, "content": message.content})
        reply = self.episode.model(
            "orchestrator", rows,
            response_format={"type": "json_object"} if json_output else None,
        )
        content = reply["text"]
        self.episode.coordination.append({"kind": "ledger_call", "json": bool(json_output), "output": content})
        usage = reply["usage"]
        return CreateResult(
            finish_reason="length" if reply["finish_reason"] == "length" else "stop",
            content=content, cached=False,
            usage=RequestUsage(prompt_tokens=usage["input_tokens"], completion_tokens=usage["output_tokens"]),
        )

    async def create_stream(self, messages, **kwargs):
        yield await self.create(messages, **kwargs)

    async def close(self) -> None:
        pass

    def actual_usage(self) -> RequestUsage:
        usage = self.episode.usage["orchestrator"]
        return RequestUsage(prompt_tokens=usage.get("input_tokens", 0), completion_tokens=usage.get("output_tokens", 0))

    def total_usage(self) -> RequestUsage:
        return self.actual_usage()

    def count_tokens(self, messages, *, tools=()) -> int:
        return sum(max(1, len(str(message.content)) // 4) for message in messages)

    def remaining_tokens(self, messages, *, tools=()) -> int:
        return max(0, 32768 - self.count_tokens(messages, tools=tools))


class ToolSandboxParticipant(BaseChatAgent):
    def __init__(self, episode: NativeEpisode, role: str, description: str):
        super().__init__(role, description)
        self.episode = episode
        self.context: list[dict[str, Any]] = []

    @property
    def produced_message_types(self):
        return (TextMessage,)

    async def on_messages(self, messages, cancellation_token) -> Response:
        incoming = [message for message in messages if isinstance(message, TextMessage)]
        self.context.extend({"source": message.source, "content": message.content} for message in incoming)
        instruction = incoming[-1].content if incoming else "Continue the current task."
        output = self.episode.dispatch(self.name, instruction, self.context)
        self.context.append({"source": self.name, "content": output})
        return Response(chat_message=TextMessage(content=output, source=self.name))

    async def on_reset(self, cancellation_token) -> None:
        self.context.clear()


async def _run(episode: NativeEpisode) -> str:
    participants = [ToolSandboxParticipant(episode, role, text) for role, text in episode.roles.items()]
    team = MagenticOneGroupChat(
        participants, LedgerClient(episode),
        # v0.7.5 checks n_rounds > max_turns before incrementing it.
        max_turns=episode.budget["dispatches"] - 1,
    )
    task = episode.task + (
        "\nWork inside the ToolSandbox world through the specialist tools. "
        "Ask the clarification specialist when you need information from the simulated user. "
        "Do not claim an action succeeded unless the evidence supports it."
    )
    try:
        finished = await team.run(task=task)
    except RuntimeError as exc:
        # AutoGen serializes exceptions raised inside team participants.
        kind, _, reason = str(exc).partition("\n")[0].partition(": ")
        if kind == "EpisodeLimit":
            raise EpisodeLimit(reason) from exc
        raise
    reason = finished.stop_reason or ""
    episode.coordination.append({"kind": "stop", "reason": reason})
    if finished.messages and isinstance(finished.messages[-1], TextMessage):
        message = finished.messages[-1]
        if message.source not in {*episode.roles, "user"}:
            episode.finish(message.content)
    return "executor_budget" if reason.startswith("Max rounds") else "policy_stop"


def run(episode: NativeEpisode) -> str:
    return asyncio.run(_run(episode))
