"""Post-hoc tool-only check. Never send reference arguments to a model."""
from pathlib import Path
import json
from tau2.domains.retail.tools import RetailDB, RetailTools, RETAIL_DB_PATH

ROOT = Path(__file__).resolve().parents[1]/"runs/tau2_global"
PRIOR = ROOT/"jev-feedback-qwen35-2b-s42"/"dual/retail-038"
OUT = ROOT/"jev-action-feedback-s42"


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def main():
    t = read(PRIOR/"trajectory.json")
    assert t["simulation"]["task_id"] == "37"
    prefix = t["simulation"]["messages"][:38]
    calls = [c for m in prefix if m["role"]=="assistant" for c in m.get("tool_calls") or []]
    assert all(c["name"].startswith(("get_", "find_")) for c in calls[:-1])
    assert calls[-1]["name"]=="modify_pending_order_items"
    db = RetailDB.load(RETAIL_DB_PATH)
    try:
        RetailTools(db).modify_pending_order_items(**calls[-1]["arguments"])
    except ValueError as exc:
        assert str(exc) in prefix[33]["content"]
    else:
        raise ValueError("Could not reproduce observed tool failure")
    assert db == RetailDB.load(RETAIL_DB_PATH)
    route = t["routes"][18]
    draft = route["screen"]["state"]["unexecuted_proposal"]["calls"][0]["args"]
    new = read(OUT/"probe/prior-retail-038-19/prerequisite.json")["tool_calls"][0]
    assert new["name"]=="retail__modify_pending_order_items"
    reference, = [r["action"]["arguments"] for r in read(PRIOR/"result.json")["reward_info"]["action_checks"]
                  if r["action"]["name"]=="modify_pending_order_items"]
    report = {}
    for label, args in (("draft",draft),("revised",new["arguments"]),("reference",reference)):
        tools = RetailTools(db.model_copy(deep=True))
        try:
            order = tools.modify_pending_order_items(**args)
        except ValueError as e:
            report[label] = dict(error=str(e))
        else:
            prices = [tools._get_variant(i.product_id,i.item_id).price for i in order.items]
            report[label] = dict(status=order.status, item_sum=round(sum(item.price for item in order.items),2),
                                 stored=[i.price for i in order.items], catalog=prices,
                                 catalog_sum=round(sum(prices),2), same_arguments=args==reference,
                                 refund=round(order.payment_history[-1].amount,2))
    print(report)
    (OUT/"retail_check.json").write_text(json.dumps(report,indent=2),encoding="utf8")


if __name__=="__main__":
    main()
