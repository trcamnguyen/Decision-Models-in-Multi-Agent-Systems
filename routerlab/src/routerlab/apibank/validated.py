"""Conservative, non-official next-call metric for pinned API-Bank data.

Parsing never evaluates expressions. Only a target-matched local API can run.
Ground-truth checks and model calls use the same parser and execution path.
"""
import ast
import json
import math
import re
from copy import deepcopy

VERSION = "validated-v1"
ONLINE = {"Dictionary", "Translate"}


def cohort(batch, quarantine):
    if set(quarantine) - {p.episode for p in batch} or not all(quarantine.values()):
        raise ValueError("Invalid episode exclusions")
    return [p for p in batch if p.episode not in quarantine]


def literal(node):
    if isinstance(node, ast.Constant) and type(node.value) in (str, int, float, bool):
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        if isinstance(node.operand, ast.Constant) and type(node.operand.value) in (int, float):
            return -node.operand.value
    if isinstance(node, ast.List):
        return [literal(x) for x in node.elts]
    if isinstance(node, ast.Dict):
        keys = [literal(x) for x in node.keys]
        if all(isinstance(k, str) for k in keys) and len(set(keys)) == len(keys):
            return {k: literal(v) for k, v in zip(keys, node.values)}
    raise ValueError("Expected literal")


def parse(text):
    if not isinstance(text, str) or len(text) > 8192 or not re.fullmatch(r"\[[A-Za-z]\w*\(.*\)\]", text):
        raise ValueError("Expected a single bracketed call")
    try:
        tree = ast.parse(text, mode="eval").body
    except (SyntaxError, RecursionError) as exc:
        raise ValueError("Malformed call") from exc
    if not isinstance(tree, ast.List) or len(tree.elts) != 1:
        raise ValueError("Expected one call")
    fn = tree.elts[0]
    if not isinstance(fn, ast.Call) or not isinstance(fn.func, ast.Name) or fn.args:
        raise ValueError("Only named arguments allowed")
    args = {}
    for kw in fn.keywords:
        if not kw.arg or kw.arg in args:
            raise ValueError("Invalid or duplicate argument")
        args[kw.arg] = literal(kw.value)
    return fn.func.id, args


def typed(value, kind):
    if kind == "str" and isinstance(value, str):
        return value
    if kind == "int" and type(value) in (int, str) and re.fullmatch(r"-?\d+", str(value)):
        return int(value)
    if kind == "float" and type(value) in (int, float, str) and re.fullmatch(
            r"-?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?", str(value)):
        number = float(value)
        if math.isfinite(number):
            return number
    if kind == "bool" and str(value).lower() in ("true", "false"):
        return str(value).lower() == "true"
    if kind in ("list", "list(str)"):
        if isinstance(value, str):
            try:
                value = literal(ast.parse(value, mode="eval").body)
            except (SyntaxError, RecursionError) as exc:
                raise ValueError("Malformed list") from exc
        if isinstance(value, list) and (kind == "list" or all(isinstance(x, str) for x in value)):
            return value
    raise ValueError("Invalid argument type")


def convert(schema, args):
    if args.keys() - schema.keys():
        raise ValueError("Unexpected argument")
    return {k: typed(v, schema[k]["type"]) for k, v in args.items()}


def render(name, args):
    return "[" + name + "(" + ", ".join(f"{k}={v!r}" for k, v in args.items()) + ")]"


def gold_call(point):
    target = point.target
    return render(target["api_name"], target["param_dict"])


def signatures(output):
    tools = output if isinstance(output, list) else [output]
    return [(t["name"], {k: v["type"] for k, v in t["input_parameters"].items()},
             {k: v["type"] for k, v in t["output_parameters"].items()}) for t in tools]


def scene(output):
    return [dict(device, name=device["name"].casefold()) for device in output]


def equivalent(name, args, gold):
    """Tighten fields ignored by upstream, while keeping explicit native normalizations."""
    if name == "ToolSearcher":
        return bool(args.get("keywords", "").strip())
    if args.keys() != gold.keys():
        return False
    for k, v in args.items():
        target = gold[k]
        if json.dumps(v, sort_keys=True) == json.dumps(target, sort_keys=True):
            continue
        if name == "Calculator" and k == "formula" and v.replace(" ", "") == target.replace(" ", ""):
            continue
        if (name, k) in {("QueryScene", "name"), ("EmergencyKnowledge", "symptom"),
                         ("SymptomSearch", "symptom"), ("QueryStock", "stock_code")}:
            if v.strip().casefold() == target.strip().casefold():
                continue
        if name == "QueryHistoryToday" and k == "date" and re.fullmatch(r"\d{4}-\d\d-\d\d", v):
            if v[5:] == target:
                continue
        return False
    return True


def verdict(ok, reason, **details):
    return dict(correct=ok, reason=reason, **details)


class Validated:
    """Instantiate inside native(root). Never reuse a mutated tool or judge object."""

    def __init__(self, catalog):
        from tool_manager import ToolManager
        from lv3_evaluator import split_by_uppercase

        self.split = split_by_uppercase
        self.catalog = catalog
        self.templates = {False: ToolManager("./apis"), True: ToolManager("./lv3_apis")}

    def arguments(self, point, name, args):
        if name in ONLINE:
            raise RuntimeError("Network tool outside audited data")
        return convert(self.catalog[point.level][name]["input_parameters"], args)

    def execute(self, point, manager, name, args):
        kwargs = deepcopy(args)
        if point.level == 3 and name == "ToolSearcher":
            kwargs["keywords"] = self.split(kwargs["keywords"])
        # ToolManager expects the string 'True' for a boolean and an actual list for arrays.
        for key, value in list(kwargs.items()):
            if isinstance(value, bool):
                kwargs[key] = str(value)
        result = manager.api_call(name, **kwargs)
        if name in {"SearchEngine", "ToolSearcher"} and result.get("exception"):
            if name != "ToolSearcher" or "NoneType" not in result["exception"]:
                raise RuntimeError("Search backend failed: " + result["exception"])
        return result

    def manager(self, point):
        template = self.templates[point.level == 3]
        # Copy every database reachable by the prefix or target, including token checks.
        names = {event["name"] for event in point.history if event["role"] == "API"}
        names.update(("CheckToken", point.target["api_name"]))
        needed = {id(api["init_database"]) for api in template.apis
                  if "init_database" in api and api["name"] in names}
        unused = {id(db): db for db in template.init_databases.values() if id(db) not in needed}
        tools = deepcopy(template, unused)
        for event in point.history:
            if event["role"] != "API" or event["name"] == "ToolSearcher":
                continue  # retrieval does not modify state
            name = event["name"]
            args = self.arguments(point, name, event["arguments"])
            result = self.execute(point, tools, name, args)
            if result["exception"] is not None:
                raise RuntimeError(f"Cannot restore prefix for {point.key}: {name}")
        return tools

    def __call__(self, point, text):
        try:
            name, args = parse(text)
        except ValueError:
            return verdict(False, "invalid_format")
        if name != point.target["api_name"]:
            return verdict(False, "wrong_name")
        expected = point.target["result"]
        try:
            args = self.arguments(point, name, args)
        except (ValueError, OverflowError):
            return verdict(False, "invalid_arguments")
        gold = self.arguments(point, name, expected["input"])
        if not equivalent(name, args, gold):
            fields = sorted(k for k in args.keys() | gold.keys() if args.get(k) != gold.get(k))
            # Free prose can be paraphrased or change the intent completely. A success
            # response from the simulator cannot distinguish those cases.
            if (fields and set(fields) <= {"content", "meeting_topic", "subject"}
                    and all(isinstance(args.get(k), str) and args[k].strip() for k in fields)):
                result = self.execute(point, self.manager(point), name, args)
                if result["exception"] is None and result["output"] == expected["output"]:
                    return verdict(None, "needs_review", differing_fields=fields, result=result)
            return verdict(False, "argument_mismatch", differing_fields=fields)
        tools = self.manager(point)
        result = self.execute(point, tools, name, args)
        if result["exception"] is not None or result["output"] is None:
            return verdict(False, "execution_failed", result=result)
        actual, target = deepcopy(result), deepcopy(expected)
        if name == "ToolSearcher":
            if signatures(actual["output"]) != signatures(target["output"]):
                return verdict(False, "wrong_retrieval", result=result)
            # Only documentation may differ. Use signatures on both sides of the comparison.
            actual["output"], target["output"] = signatures(actual["output"]), signatures(target["output"])
        elif name == "QueryScene":
            actual["output"], target["output"] = scene(actual["output"]), scene(target["output"])
        elif name == "DeleteMeeting":
            # The upstream checker reads 'time', but the schema returns 'start_time'.
            # All six arguments have already been compared, including end_time.
            for item in (actual, target):
                item["input"]["time"] = item["input"]["start_time"]
        elif name == "NearbyRestaurants":
            actual["output"] = json.loads(json.dumps(actual["output"]))  # coordinate tuples
        if name not in {"RegisterUser", "AppointmentRegistration"} and actual["output"] != target["output"]:
            return verdict(False, "output_mismatch", result=result)
        if name == "RegisterUser" and not result["output"].get("token"):
            return verdict(False, "missing_token", result=result)
        if name == "AppointmentRegistration" and not re.fullmatch(r"\d{8}", str(result["output"])):
            return verdict(False, "missing_id", result=result)
        ok = tools.init_tool(name).check_api_call_correctness(actual, target)
        return verdict(bool(ok), "pass" if ok else "checker_rejected", result=result)
