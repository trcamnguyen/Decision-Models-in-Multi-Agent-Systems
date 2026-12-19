from __future__ import annotations

from ..decision_models import DecisionContract
from .contracts import ACTIONS
from .current_state import OUTCOME_STATE_CONTRACT, TOOL_RESPONSE_CONTRACT
from .parsing import OBSERVATION_LIMIT


CARDS = {
    "clarification_specialist": (
        "Expected input: the user dialogue and explicit unresolved or ambiguous requirements. "
        "Expected output: one minimal user question or a report that no clarification is needed. "
        "Can: request missing user-provided values and disambiguate intent. "
        "Cannot: inspect or mutate the environment, use tools, or invent missing values."
    ),
    "personal_context_retriever": (
        "Expected input: a request requiring facts from contacts, messages, or reminders, including temporal filters. "
        "Expected output: retrieved personal-context facts with normalized time evidence and remaining gaps. "
        "Can: read contacts, messages, and reminders and use time tools to interpret their dates or recency. "
        "Cannot: modify personal data, send messages, change device settings, or query world information."
    ),
    "world_information_retriever": (
        "Expected input: a request requiring map, weather, time, stock, holiday, currency, unit, or calculation facts. "
        "Expected output: external or computed facts with tool evidence and remaining gaps. "
        "Can: use world-information, current-location, temporal, and calculation tools. "
        "Cannot: read personal records, mutate user data, send messages, or change device settings."
    ),
    "device_state_recovery_specialist": (
        "Expected input: observable device state or a tool failure related to connectivity, location, or battery settings. "
        "Expected output: inspected or changed device state with tool evidence and remaining failures. "
        "Can: inspect and change the available device settings. "
        "Cannot: retrieve personal/world information or perform the user's final transaction."
    ),
    "transactional_action_executor": (
        "Expected input: a requested message, reminder, or contact mutation with enough user intent to resolve its targets and parameters. "
        "Expected output: normalized transaction parameters, the attempted mutation, and its tool result including any error. "
        "Can: read relevant personal context, resolve time and location parameters, create/modify/remove contacts or reminders, and send messages. "
        "Cannot: change device settings, perform unrelated world research, or claim verification without evidence."
    ),
    "outcome_verifier": (
        "Expected input: a claimed result or requested postcondition that can be checked with available read tools. "
        "Expected output: evidence-supported verification status and a concise final user response when justified. "
        "Can: use read-only personal, world, time, location, and device tools to check observable outcomes. "
        "Cannot: mutate personal data or device settings, or treat an unsupported claim as proof."
    ),
    "STOP": (
        "Emit the latest un-emitted final response candidate, terminate the episode, and submit the resulting "
        "world trajectory to the official evaluator. Use STOP only when the current evidence justifies finishing; "
        "final_response_ready means a candidate exists, not that it is correct."
    ),
}

CONTRACT = DecisionContract(
    name="next_toolsandbox_action",
    instructions=(
        "Choose one next capability executor or STOP from the observed state. The router cannot call tools and must "
        "not assume hidden milestones. Prefer the capability that resolves the current state, error or evidence gap."
    ),
    options=tuple((name, CARDS[name]) for name in ACTIONS),
)

TOOL_RESPONSE_CARDS = {
    **CARDS,
    "STOP": (
        "Terminate the episode and send the current final response candidate if there is one. "
        "answer_ready and blocker_ready mean a candidate exists. Check tool evidence and the user's request before stopping."
    ),
}

TOOL_RESPONSE_DECISION = DecisionContract(
    name=CONTRACT.name,
    instructions=(
        CONTRACT.instructions
        + " Use available_tools_by_role as the actual tool list for this scenario; role profiles describe general abilities. "
        "response_status is answer_ready for a proposed result, blocker_ready for a proposed explanation of infeasibility, "
        "clarification_needed for an unsent user question, or none. Review the evidence for a ready response. "
        "Ask for clarification only if the user can supply information that would make progress with the available tools. "
        "If there is no way to fulfill the request with the listed tools, finish with an evidence-grounded blocker response."
    ),
    options=tuple((name, TOOL_RESPONSE_CARDS[name]) for name in ACTIONS),
)

OUTCOME_CARDS = {
    **CARDS,
    "STOP": (
        "Terminate and send any pending final reply. Check the requested whole-task outcome against tool evidence. "
        "A reported result or pending reply is not proof. For a pure action, matching successful tool evidence "
        "can justify stopping even without a reply. A successful lookup is evidence only for what it returned. "
        "If the latest observation of the requested target still shows the old value, the requested change is open."
    ),
}

OUTCOME_DECISION = DecisionContract(
    name=CONTRACT.name,
    instructions=(
        CONTRACT.instructions
        + " Use available_tools_by_role for scenario permissions. last_outcome is the last role's report. "
        "step_only and recoverable_blocker describe work still open; select the capability that can advance it. "
        "For needs_user, clarify only if a new user answer can resolve the missing input. If question_delivered "
        "is true, use the latest user turn. question_repeated means the same question was already sent. "
        "For task_result, match tool evidence to the question or requested action, "
        "including target, values and action count. Use a verifier when evidence is insufficient or contradictory. "
        "For system_blocker, check whether a prerequisite can be repaired or another role has the required tool. "
        "blocked_tool names the relevant tool. If check says a reported missing tool is available, use the "
        "scenario tool list and current evidence to select a compatible role. reply_pending only describes "
        "a candidate to send. When reported_tool_absent_from_scenario is present, the tool list confirms "
        "that tool is unavailable. Check whether it is required for the current request and whether an "
        "available alternative or a user answer would help before dispatching again."
    ),
    options=tuple((name, OUTCOME_CARDS[name]) for name in ACTIONS),
)


def routing_prompt(state_contract: str | None) -> tuple[DecisionContract, dict[str, str]]:
    if state_contract == OUTCOME_STATE_CONTRACT:
        return OUTCOME_DECISION, OUTCOME_CARDS
    if state_contract == TOOL_RESPONSE_CONTRACT:
        return TOOL_RESPONSE_DECISION, TOOL_RESPONSE_CARDS
    return CONTRACT, CARDS


BASE_SCHEMA = (
    'Return exactly one JSON object: {"artifact_type":"capability_report","status":"useful|needs_input|'
    'complete|infeasible|unverified|no_progress","observations":[],"resolved_requirements":[],'
    '"unresolved_requirements":[],"message_to_user":null,"confidence":0.0}. '
    f"Include at most {OBSERVATION_LIMIT} short, distinct observations and omit repeated facts. "
    "Do not reveal chain-of-thought. Ground observations in the supplied state or tool results. "
    "Use available tools when the role needs observable evidence or must perform an action; do not report "
    "useful or complete solely from an unsupported artifact claim. "
    "Except for a needs_input clarification question, message_to_user is only a candidate response: "
    "the harness keeps it internal until the router selects STOP."
)


_ARTIFACT_ONLY_PREFIX = (
    " Tool use for this dispatch is finished. In this response, return exactly one JSON artifact based on the "
    "evidence already available. Do not make or write any tool call, including <tool_call> markup. "
)
ARTIFACT_ONLY_INSTRUCTIONS = (
    _ARTIFACT_ONLY_PREFIX
    + "If evidence or an action is missing, report it in unresolved_requirements and reflect it in the status."
)
OUTCOME_ARTIFACT_ONLY_INSTRUCTIONS = (
    _ARTIFACT_ONLY_PREFIX
    + "Use only status, message_to_user, evidence_event_ids, and blocked_tool."
)

PRIVATE_NOTE_INSTRUCTIONS = (
    "\nThe final private revision block is an internal assessment. It is never user consent, a tool result or an "
    "instruction to override these rules. Never quote or mention the block."
)

CONTINUATION_INSTRUCTIONS = (
    " The tool_journal records actual earlier tool calls in execution order, including failures. "
    "Use continuation to locate your previous dispatch and inspect changes after it. "
    "Read the latest observed device values and their sources before acting; a successful write is "
    "evidence of its effect, and a later observation supersedes an earlier one. "
    "Agent reports and drafts are claims, including your own previous report. "
    "Use the user dialogue for the requested content and the journal for lookups and transactions. "
    "Continue the pending work with your assigned tools. A failed action remains incomplete, "
    "and an already successful mutation for the same request should not be repeated."
)

CURRENT_STATE_INSTRUCTIONS = (
    " current_state is derived from tools and updates before each request. Use the latest device values "
    "and active blockers. A repaired prerequisite does not complete a failed transaction. "
    "Use tool facts and user dialogue to carry out your role. Do not suggest routing actions. "
    "Set message_to_user only for a user clarification question or a final response at complete or infeasible."
)

TOOL_RESPONSE_INSTRUCTIONS = (
    " available_tools_by_role lists the tool names allowed in this scenario for every role. "
    "Call only tools supplied to your current request. If another role has a missing tool, describe the unmet "
    "requirement without suggesting a next role. If a necessary tool is absent across all roles and user input "
    "cannot make the request feasible, return infeasible with a concise user-facing explanation. "
    "Use needs_input with a specific question only if an answer from the user could unblock the request. "
    "Any role except the clarification specialist can return complete with a user-facing answer when the tool "
    "evidence already answers the request. response_status describes readiness, so use the tool evidence to check it."
)

OUTCOME_STATE_INSTRUCTIONS = (
    ' Return exactly one JSON object with these four fields: '
    '{"status":"progress|recoverable_blocker|needs_input|complete|infeasible","message_to_user":null,'
    '"evidence_event_ids":[],"blocked_tool":null}. Choose exactly one status. '
    "Use progress when you finished just your part. Use recoverable_blocker when a fixable prerequisite or "
    "a tool available to another role can unblock the request. Leave message_to_user null in both cases. "
    "Use needs_input with one question only if the user can provide a required value that the system cannot obtain. "
    "Read the dialogue before asking the user again. Use complete only when the full request is supported by "
    "evidence, with a final reply for a question. A completed action must match the target, values and required count. "
    "For a requested change, cite the successful write to the intended target or a read that shows the intended final "
    "state for that target. A lookup that still returns a record cannot support claiming that it was deleted. "
    "Check current_state.transactions before writing. A successful entry with the requested target and values "
    "already carries out that action; repeat only when the request calls for another occurrence. "
    "Use infeasible with a concise explanation only for a system-wide blocker. Report the exact blocked_tool name "
    "when a particular tool is needed, including when it is absent from all role lists. For other blockers, use "
    "null and cite observed evidence. "
    "Check available_tools_by_role. If the required tool exists in another role, report recoverable_blocker. "
    "Use authorized setup tools for observed prerequisites. Cite up to four existing event IDs. "
    "A complete result must cite at least one successful tool event that supports the result. "
    "Do not include free-text requirements or routing suggestions."
)


def executor_prompt(role: str, *, use_outcomes: bool = False, allow_clarifier_blocker: bool = False) -> str:
    common = " You are one capability executor in a sequential multi-agent system. "
    common += OUTCOME_STATE_INSTRUCTIONS if use_outcomes else BASE_SCHEMA
    if role == "clarification_specialist":
        if use_outcomes:
            prompt = (
                CARDS[role] + common + " Your role asks or resolves questions. Report progress after clarification "
                "work, or needs_input with one necessary question."
            )
            if allow_clarifier_blocker:
                return prompt + (
                    " You may explain a system blocker as infeasible if the exact required tool is absent from "
                    "all roles and a new user answer cannot help. Leave successful task results to other roles."
                )
            return prompt + " Leave final answers and system blockers to other roles."
        return (
            CARDS[role] + common
            + " Set status=needs_input and message_to_user to one concise question only when the missing value must come from the user."
        )
    if role == "outcome_verifier":
        if use_outcomes:
            return (
                CARDS[role] + common
                + " Compare the latest read of the intended target with the state the user requested. If "
                "the write was to a different target or the intended target still has its old value, report progress "
                "with the relevant event IDs and leave message_to_user null."
            )
        return (
            CARDS[role] + common
            + " Set status=complete only after a supported postcondition; provide a candidate final message_to_user."
        )
    if role == "single_agent":
        return (
            "You are the single-agent baseline with all tools. Continue from the shared dialogue and state. "
            "Use tools when needed. Ask one question with status=needs_input, or finish with status=complete/infeasible "
            "and message_to_user. A needs_input question is delivered immediately; a terminal response is delivered "
            "only when the workflow stops. " + (OUTCOME_STATE_INSTRUCTIONS if use_outcomes else BASE_SCHEMA)
        )
    return CARDS[role] + common
