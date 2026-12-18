"""Global dynamic pool. Only the environment dispatcher knows the actual domain."""
from dataclasses import asdict
import json
import time
from urllib.error import URLError

from tau2.agent.llm_agent import LLMAgent, SYSTEM_PROMPT, AGENT_INSTRUCTION
from tau2.data_model.message import AssistantMessage, MultiToolMessage, SystemMessage
from tau2.utils.llm_utils import generate

from .config import DecisionModelConfig
from .decision_models import DecisionContract, DecisionHTTPError, build_decision_adapter
from .tau2_global import Dispatch, DOMAINS
from .telecom import contracts as tc
from .telecom.state import public_messages

ROUTER = DecisionModelConfig(name="jev", provider="openrouter", context_limit=32768, timeout_seconds=45)
AIR = "calculate get_flight_status get_reservation_details get_user_details list_all_airports search_direct_flight search_onestop_flight transfer_to_human_agents"
SHOP = "calculate find_user_id_by_email find_user_id_by_name_zip get_item_details get_order_details get_product_details get_user_details list_all_product_types transfer_to_human_agents"
ROLES = {
    "airline_booking": ("Search flights and book new reservations. Check itinerary, total for all travelers and payment method.", AIR+" book_reservation"),
    "airline_changes": ("Change existing flights, passengers or baggage. Reconcile total price difference and the customer's authorization.", AIR+" update_reservation_baggages update_reservation_flights update_reservation_passengers"),
    "airline_cancel": ("Check cancellation eligibility and refund conditions separately for each reservation and cancel authorized reservations.", AIR+" cancel_reservation"),
    "airline_compensation": ("Investigate flight delays or disruption complaints, check eligibility and issue permitted compensation.", AIR+" send_certificate"),
    "retail_lookup": ("Authenticate, research products and orders, compare variants, reconcile all relevant items and totals across orders.", SHOP),
    "retail_pending": ("Modify or cancel pending orders, change addresses or payment. Verify the exact subset of items and total before committing.", SHOP+" cancel_pending_order modify_pending_order_address modify_pending_order_items modify_pending_order_payment modify_user_address"),
    "retail_return": ("Return delivered items. Check order, original items, refund method and all requested changes before submitting.", SHOP+" return_delivered_order_items"),
    "retail_exchange": ("Exchange delivered items. Match order, original variants, replacements, price and authorization before submitting.", SHOP+" exchange_delivered_order_items"),
    **{"telecom_"+short: (tc.CARDS[role], " ".join(sorted(tc.ROLE_TOOLS[role])))
       for short,role in zip(("account","billing","network","mobile"),tc.ROLES,strict=True)}
}
CONTRACT = DecisionContract("next_action",
    "Choose one specialist for the next customer service action or STOP. Infer the service from the customer's request. "
    "Any specialist can talk, identify the customer, inspect relevant records or transfer. Choose one with authority "
    "for the next operation. Keep or switch based on the evidence. Failed tools, instructions and guesses do not prove success. "
    "STOP ends the conversation immediately without a final reply. Do not stop if questions, communication or useful actions remain.",
    tuple((role,desc) for role,(desc,_) in ROLES.items())+(("STOP",tc.CARDS["STOP"]),))


def pool(bundle):
    policy, tools = bundle
    profiles = {}
    covered = set()
    for role,(desc,names) in ROLES.items():
        dom = role.split("_")[0]
        rules = policy.split(f"<{dom}>\n",1)[1].split(f"\n</{dom}>",1)[0]
        allowed = {dom+"__"+n for n in names.split()}
        visible = [t for t in tools if t.name in allowed]
        if {t.name for t in visible} != allowed:
            raise ValueError(role)
        covered.update(allowed)
        scope = (f"You are the {role} specialist. {desc} Use exact tool names starting with {dom}__. "
                 "Continue the shared conversation as the same representative. Do not announce roles or suggest a next agent. "
                 "Use previous results and customer corrections. Follow the policy below.\n"+rules)
        profiles[role] = (SYSTEM_PROMPT.format(agent_instruction=AGENT_INSTRUCTION,domain_policy=scope),visible)
    if covered != {t.name for t in tools}:
        raise ValueError("Incomplete pool")
    return profiles


def view(messages, previous):
    rows = [r for m in messages for r in public_messages(m)]
    requests = [r["content"] for r in rows if r["role"]=="user"]
    recent = []
    for row in rows[-10:]:
        text = row.get("content") or ""
        event = dict(source=row["role"], text=text[:550])
        if len(text)>550:
            event.update(clipped=True)
        if row["role"]=="tool":
            event["error"]=row["error"]
        if row.get("tool_calls"):
            event["calls"]=[dict(name=c["name"],args=json.dumps(c["arguments"])[:260]) for c in row["tool_calls"]]
        recent.append(event)
    return dict(opening=requests[0][:900] if requests else "", latest_customer=requests[-1][:900] if requests else "",
                previous_specialist=previous, recent_events=recent)


def decide(adapter, state):
    for attempt in range(3):
        try:
            answer = adapter.decide(state)
            break
        except (DecisionHTTPError, URLError, TimeoutError, ConnectionError, json.JSONDecodeError) as exc:
            if attempt==2 or getattr(exc,"status",500) not in (408,429,500,502,503,504):
                raise
            time.sleep(2**attempt)
    usage=asdict(answer.usage)
    if not {"cost","cost_usd"}.intersection(answer.raw.get("usage") or {}):
        usage["cost_usd"]=None
    return dict(choice=answer.choice, usage=usage, metadata=answer.metadata, attempts=attempt+1,
                confidence=answer.confidence, probabilities=answer.probabilities)


class Dynamic(LLMAgent):
    stopped = False

    def is_stop(self, message):
        return self.stopped and message.content==tc.STOP_MARKER and not message.tool_calls

    def generate_next_message(self, message, state):
        if isinstance(message, MultiToolMessage):
            state.messages.extend(message.tool_messages)
        else:
            state.messages.append(message)
        observable=view(state.messages,self.routes[-1]["choice"] if self.routes else None)
        decision=decide(self.adapter,observable)
        self.routes.append(dict(state=observable,**decision))
        role=decision["choice"]
        if role not in dict(CONTRACT.options) or decision["metadata"].get("refusal") or decision["metadata"].get("input_truncated"):
            raise ValueError("Invalid decision")
        if role=="STOP":
            self.stopped=True
            return AssistantMessage(role="assistant",content=tc.STOP_MARKER,cost=0.0,
                usage={"prompt_tokens":0,"completion_tokens":0}),state
        prompt,visible=self.profiles[role]
        reply=generate(model=self.llm, tools=list(visible),
                       messages=[SystemMessage(role="system",content=prompt)]+state.messages,
                       call_name="agent_response", **self.llm_args)
        state.messages.append(reply)
        names={t.name for t in visible}
        dispatch=self.dispatch
        self.routes[-1]["outside_mask"]=[c.name for c in reply.tool_calls or [] if c.name not in names]
        restricted=Dispatch(dispatch.domain,{n.partition("__")[2] for n in names if n.startswith(dispatch.domain+"__")},dispatch.log)
        return restricted.decode(reply),state


def attach(obj,bundle):
    policy,tools=bundle
    agent=Dynamic(tools=list(tools),domain_policy=policy,llm=obj.agent.llm,llm_args=obj.agent.llm_args)
    agent.profiles=pool(bundle)
    agent.routes=[]
    agent.dispatch=obj.agent.dispatch
    _,agent.adapter=build_decision_adapter(ROUTER,contract=CONTRACT)
    obj.agent=agent
    return obj
