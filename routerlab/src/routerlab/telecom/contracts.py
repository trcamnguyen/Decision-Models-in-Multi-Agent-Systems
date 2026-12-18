from __future__ import annotations

from ..decision_models import DecisionContract

ROLES = (
    "account_line_specialist",
    "billing_data_specialist",
    "network_connectivity_specialist",
    "mobile_data_mms_specialist",
)
ACTIONS = ROLES + ("STOP",)
SINGLE = "single_agent"
STOP_MARKER = "###ROUTERLAB_STOP###"

IDENTITY_READ = frozenset({"get_customer_by_phone", "get_customer_by_id",
                           "get_customer_by_name", "get_details_by_id"})
ACCOUNT_WRITE = frozenset({"suspend_line", "resume_line", "enable_roaming", "disable_roaming"})
BILLING_READ = frozenset({"get_bills_for_customer", "get_data_usage"})
BILLING_WRITE = frozenset({"send_payment_request", "refuel_data"})
ESCALATION = frozenset({"transfer_to_human_agents"})
# All roles may ask questions or relay instructions. The caller's phone tools
# are never in this mapping: they belong exclusively to the native user.
ROLE_TOOLS = {
    ROLES[0]: IDENTITY_READ | ACCOUNT_WRITE | BILLING_READ | ESCALATION,
    ROLES[1]: IDENTITY_READ | BILLING_READ | BILLING_WRITE | ESCALATION,
    ROLES[2]: IDENTITY_READ | ESCALATION,
    ROLES[3]: IDENTITY_READ | frozenset({"get_data_usage"}) | ESCALATION,
}
ASSISTANT_TOOLS = frozenset().union(*ROLE_TOOLS.values())
CARDS = {
    ROLES[0]: "Identify customer/line, inspect service status and account, manage line suspension/resumption and carrier roaming; ask for relevant information or guide the caller on account-related steps.",
    ROLES[1]: "Investigate billing, overdue bills and data quota; send policy-authorized payment requests or refill data. If payment is needed, guide caller and wait for confirmation.",
    ROLES[2]: "Diagnose radio/network connectivity, SIM, airplane mode, signal and network mode. Guide the caller through one device action or check at a time; inspect relevant account/line details if useful.",
    ROLES[3]: "Diagnose mobile data and MMS, APN, data saver, Wi-Fi, VPN, app permissions and related settings. Guide the caller through one check/action at a time; read account/data usage where relevant.",
    "STOP": "End this assistant's participation now without any extra tool call or user-facing answer; only when evidence supports ending or no further useful action is possible. Native evaluator determines success.",
}
CONTRACT = DecisionContract(
    "next_action",
    "Choose one specialist or STOP for the next assistant turn in dual-control Telecom. "
    "Use only observed dialogue and assistant tool results. User-side actions are only known as reported in the dialogue. "
    "Do not infer successful resolution from an instruction, role assignment, or claim. "
    "Continue the same role if warranted; switch based on observation, not a preset workflow. "
    "Do not select tools yourself, invent hidden state, or treat STOP as a success label.",
    tuple(CARDS.items()),
)


def check_inventory(names):
    actual = set(names)
    if actual != ASSISTANT_TOOLS:
        raise ValueError(f"Telecom assistant-tool inventory drift: missing={sorted(ASSISTANT_TOOLS - actual)}, unknown={sorted(actual - ASSISTANT_TOOLS)}")


def allowed_tools(role: str, names):
    allowed = ASSISTANT_TOOLS if role == SINGLE else ROLE_TOOLS[role]
    return sorted(set(names) & allowed)


def worker_instructions(role: str) -> str:
    focus = ("Generalist: solve the user's issue across all Telecom capabilities."
             if role == SINGLE else CARDS[role])
    return (
        f"You are the assistant's current {role}. {focus}\n"
        "Follow the supplied official domain policy. The conversation is shared across dispatches; "
        "continue from actual observations and existing tool results rather than restarting. "
        "Only use the assistant tools provided for this turn. User-device operations are not your tools: "
        "ask the caller to execute/check one action at a time, then wait for their response. "
        "Ask for missing information directly. Do not claim an action succeeded without evidence. "
        "Return one native assistant action: either a concise message to the user or a single function call, never both. "
        "If the issue is resolved, communicate the conclusion naturally and let the official user simulator end the call. "
        "Do not invent routing commands or output internal notes to the caller.\n"
        "STRICT FUNCTION CALL FORMAT: Call tools silently. On any turn that uses a tool, "
        "the entire response must be one function call with EMPTY message content. "
        "Omit greetings, acknowledgments, explanations and preambles such as 'Let me check'. "
        "Wait for the tool result before writing any text. On a text turn, call no tools."
    )
