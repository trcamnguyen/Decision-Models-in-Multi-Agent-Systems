"""Source-linked projections of assistant-visible observations. No task input."""
from __future__ import annotations
import json
import re

from .telecom.state import public_messages

READ_PREFIX=("get_", "search_", "list_", "find_", "calculate")
LOOKUPS={"get_customer_by_phone","get_customer_by_id","get_customer_by_name","get_details_by_id",
         "get_user_details","get_reservation_details","get_order_details","find_user_id_by_email",
         "find_user_id_by_name_zip"}
FIELDS=("customer_id user_id reservation_id order_id line_id phone_number device_id product_id item_id "
        "plan_id bill_id status roaming_enabled data_used_gb data_limit_gb data_refueling_gb "
        "new_data_refueling_gb total_due due_date amount price price_per_month data_refueling_price_per_gb "
        "cabin origin destination insurance flight_number date line_ids orders reservations").split()
CHECK=re.compile(r"\b(mbps|speed test|can(?:not|'t)? send|sent successfully|working now|still|failed|no connection|fixed|works now|successfully|resolved)\b",re.I)
DEVICE=re.compile(r"roaming|signal|airplane|cellular|vpn|wi-fi|sim card|permission|data saver|network mode|mobile data|apn|storage",re.I)
TOPICS={
    "account":("customer","line","roaming","details","bill"),
    "network":("line","details","roaming","resume"),
    "mobile":("line","details","roaming","data"),
    "billing":("payment","bill","data","plan"),
    "booking":("search","flight","reservation"),
    "cancel":("reservation","flight"),
    "changes":("reservation","flight","search"),
    "compensation":("flight","reservation","user"),
    "lookup":("order","product","item"),
    "return":("order","item","return"),
    "exchange":("order","item","product"),
    "pending":("order","item","product"),
}


def clip(value,n):
    text=value if isinstance(value,str) else json.dumps(value,ensure_ascii=False,separators=(",",":"))
    return text if len(text)<=n else text[:n]+"…"


def brief(content):
    try:
        data=json.loads(content)
    except (TypeError,ValueError):
        return clip(content,240)
    def fields(obj):
        if not isinstance(obj,dict):
            return obj
        selected={k:obj[k] for k in FIELDS if k in obj}
        if "items" in obj and isinstance(obj["items"],list):
            selected["items"]=[(x.get("item_id"),x.get("name")) for x in obj["items"] if isinstance(x,dict)]
        if "variants" in obj and isinstance(obj["variants"],dict):
            selected["variants_count"]=len(obj["variants"])
        if "message" in obj:
            selected["message"]=obj["message"]
        return selected or obj
    return clip([fields(x) for x in data[:5]] if isinstance(data,list) else fields(data),310)


def events(messages, owners):
    """Index message positions. A record exists only after a matched result."""
    pending={}
    observations=[]
    caller=[]
    for i,msg in enumerate(messages):
        row,=public_messages(msg)
        if row["role"]=="user":
            caller.append((i,row["content"]))
        elif row["role"]=="assistant":
            for call in row.get("tool_calls") or []:
                if call["id"] in pending:
                    raise ValueError("Ambiguous tool call")
                pending[call["id"]]=(i,call)
        else:
            j,call=pending.pop(row["id"])
            name=call["name"].partition("__")[-1]
            observations.append(dict(at=i,source=owners.get(j,"initial"),tool=name,
                args=clip(call["arguments"],190),result=brief(row["content"]),
                kind="error" if row["error"] or row.get("execution_status")=="rejected" else
                     "read" if name.startswith(READ_PREFIX) else "operation"))
    if pending:
        raise ValueError("Incomplete tool results in assistant state")
    return observations,caller


def snapshot(obs,caller,role=None):
    # Each selected observation keeps its source and timestamp. Keep older reads
    # only for distinct queries and never turn a request into a successful write.
    topics=TOPICS.get((role or "").partition("_")[-1],())
    latest={}
    for r in obs:
        if r["kind"]=="read":
            latest[r["tool"],r["args"]]=r
    def rank(r):
        return (any(k in r["tool"] or k in r["result"] for k in topics),r["at"])
    focus=sorted(latest.values(),key=rank,reverse=True)[:6]
    writes=[r for r in obs if r["kind"]=="operation"][-5:]
    failed=[r for r in obs if r["kind"]=="error"][-2:]
    keep={r["at"]:r for r in focus+writes+failed+obs[-2:]}
    signals={}
    for i,text in caller:
        if CHECK.search(text):
            signals["last_service_or_test_mention"]=[i,clip(text,320)]
        if DEVICE.search(text):
            signals["last_device_mention"]=[i,clip(text,320)]
    return dict(customer_request=clip(caller[0][1],480) if caller else "",
                customer_quotes=signals,tool_evidence=[keep[k] for k in sorted(keep)])


def worker_input(messages,owners,role,local):
    # Drop both sides of foreign tool exchanges. No orphan results, including
    # after a multi-tool turn. Ordinary customer-visible speech remains shared.
    hidden=set()
    view=[]
    for i,msg in enumerate(messages):
        row,=public_messages(msg)
        if local and row.get("tool_calls") and owners.get(i,role)!=role:
            hidden.update(c["id"] for c in row["tool_calls"])
            continue
        if local and row["role"]=="tool" and row["id"] in hidden:
            hidden.remove(row["id"])
            continue
        view.append(msg)
    return view
