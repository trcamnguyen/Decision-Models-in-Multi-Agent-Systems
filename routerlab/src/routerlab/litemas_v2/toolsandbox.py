"""Native ToolSandbox proposals. Preserve the original dispatcher and artifact parser."""
import json
from dataclasses import replace

from jsonschema import Draft202012Validator
from ..apibank.workflow import parse_review
from ..toolsandbox import workflow as native
from ..toolsandbox.contracts import ROUTED_ROLES
from ..litemas import toolsandbox as v1
from ..litemas.toolsandbox import REVIEW, SCREEN, Withdrawal, Worker, _add
from ..litemas.core import MAX_REVISIONS, Mode, native_draft, parameters

REPAIR = (
    ' Private repair of the rejected unexecuted draft. Return one JSON object only. '
    'For tools use {"type":"tool_calls","actions":[{"action_id":integer,"arguments":object}]}. '
    'Use zero-based indices into the ordered visible tools below. Preserve types and order. '
    'For a report use {"type":"response","content":string}. For clarification only, the string '
    'may be a single plain question ending in ?. Otherwise use the complete original capability '
    'report in its original format. Keep all clarification rules. '
    'The envelope is private. Do not put the envelope in the report.'
)


def unique(items):
    if len(dict(items)) != len(items):
        raise ValueError('Duplicate key')
    return dict(items)


def decode(raw, tools, remaining, prefix):
    data = json.loads(raw,object_pairs_hook=unique)
    json.dumps(data,allow_nan=False)
    if not isinstance(data,dict):
        raise ValueError('Expected object')
    if data.get('type')=='response' and set(data)=={'type','content'}:
        text = data['content']
        if not isinstance(text,str) or not text.strip():
            raise ValueError('Missing report')
        # Never relay an envelope as the worker report.
        if text.strip().endswith('?') and not any(c in text for c in '{}[]\n'):
            text=json.dumps(dict(status='needs_input',message_to_user=text,
                                 evidence_event_ids=[],blocked_tool=None),ensure_ascii=False)
        report = json.loads(text,object_pairs_hook=unique)
        from ..toolsandbox.parsing import OUTCOME_ARTIFACT_SCHEMA
        message = report.get('message_to_user') if isinstance(report,dict) else None
        if not Draft202012Validator(OUTCOME_ARTIFACT_SCHEMA).is_valid(report) or any(
                key in (message or '') for key in ('"action_id"', '"tool_calls"', '"type"', '"actions"')):
            raise ValueError('Invalid report envelope')
        return text, [], dict(role='assistant',content=text)
    if set(data)!={'type','actions'} or data['type']!='tool_calls':
        raise ValueError('Unexpected repair type')
    actions=data['actions']
    if not isinstance(actions,list) or not 1<=len(actions)<=remaining:
        raise ValueError('Empty or over-budget batch')
    calls, native_calls = [], []
    for index,item in enumerate(actions):
        if not isinstance(item,dict) or set(item)!={'action_id','arguments'}:
            raise ValueError('Invalid action')
        i,args=item['action_id'],item['arguments']
        if type(i) is not int or not 0<=i<len(tools) or not isinstance(args,dict):
            raise ValueError('Invalid local action or arguments')
        f=tools[i]['function']
        schema=f['parameters']
        if (args.keys()-schema.get('properties',{}).keys() or
                not Draft202012Validator(schema).is_valid(args)):
            raise ValueError('Schema mismatch')
        wire=json.dumps(args,ensure_ascii=False,allow_nan=False)
        cid=f'sr_{prefix}_{index}'
        calls.append(dict(id=cid,type='function',name=f['name'],arguments=args,raw_arguments=wire))
        native_calls.append(dict(id=cid,type='function',function=dict(name=f['name'],arguments=wire)))
    return '', calls, dict(role='assistant',tool_calls=native_calls)


class InvalidRepair(ValueError):
    pass


class Controller(v1.Controller):
    structured = False

    def worker(self, client, messages, options):
        deadline = options["deadline"]
        messages = list(messages)
        # Scenario names can describe the solution. Keep them in evaluation logs only.
        payload = json.loads(messages[1]["content"])
        payload.pop("task_id", None)
        messages[1] = dict(messages[1], content=json.dumps(payload, ensure_ascii=False))
        self.drafts = []
        self.revisions = 0
        total = {}
        while True:
            sr = self.structured and self.revisions > 0
            error = raw = None
            if sr:
                tools = options.get("tools") or []
                limit = min(payload["budget"]["tool_calls_this_dispatch"],
                            self.config["budget"]["max_tool_calls"]-self.state.tool_calls,
                            self.config["budget"]["max_tool_calls_per_dispatch"])
                info = dict(visible_tools=tools, max_calls=limit if tools else 0)
                repair = messages + [dict(role="user",content=REPAIR+json.dumps(info,ensure_ascii=False))]
                response = client.call(repair, **dict(options,tools=None,response_format={"type":"json_object"}))
                raw = response["text"]
                try:
                    if response.get("finish_reason","stop")!="stop" or response.get("tool_calls"):
                        raise ValueError("Incomplete repair")
                    text, calls, assistant = decode(raw,tools,limit,len(self.checks))
                    response = dict(response,text=text,tool_calls=calls,assistant_message=assistant)
                except (ValueError,RecursionError,OverflowError) as exc:
                    error = type(exc).__name__ + ": " + str(exc)[:120]
                    response = dict(response,text=raw,tool_calls=[])
            else:
                response = client.call(messages, **options)
            _add(self.usage["expert"], response["usage"])
            native._add_usage(total, response["usage"])
            if self.session.mode == Mode.ROUTING:
                return response
            tools = options.get("tools") or []
            calls = response["tool_calls"]
            proposal = dict(author=self.role, calls=calls, text=response["text"])
            failures = [dict(name=e.get("agent_facing_tool",e["tool"]), arguments=e["arguments"]) for e in self.state.tool_events
                        if e.get("error") and "arguments" in e]
            draft = native_draft(self.role, calls, parameters(tools), failures, text=response["text"])
            if error:
                draft = replace(draft,valid=False,error="format")
            self.drafts.append(draft)
            evidence = dict(messages=messages, available_tools=tools, unexecuted_proposal=proposal)
            request = self.project("screen", evidence)
            choice, usage = self.screen(request, deadline)
            _add(self.usage["screen"], usage)
            self.session.record("screen", request, choice, dict(SCREEN.options))
            check = dict(proposal=proposal, choice=choice, screen_usage=usage,
                         expert_usage=response["usage"])
            if sr:
                check.update(sr_raw=raw,sr_error=error)
            self.checks.append(check)
            if choice == "PASS":
                if error:
                    raise InvalidRepair(error)
                return dict(response, usage=total)
            review = self.reviewer.call(
                [dict(role="system", content=REVIEW),
                 dict(role="user", content=json.dumps(evidence, ensure_ascii=False))],
                deadline=deadline, timeout=self.config["requests"]["executor_timeout_seconds"],
                max_tokens=512, tools=None, response_format={"type":"json_object"})
            self.session.reviews += 1
            _add(self.usage["reviewer"], review["usage"])
            check.update(review_raw=review["text"], review_usage=review["usage"])
            verdict, feedback = parse_review(review["text"])
            if verdict == "ACCEPT":
                if error:
                    raise InvalidRepair(error)
                return dict(response, usage=total)
            self.revisions += 1
            if self.revisions > MAX_REVISIONS:
                self.withdrawn = True
                raise Withdrawal("revision_limit")
            # No unpaired assistant tool calls or private notes enter the native transcript.
            messages = [*messages, dict(role="user", content="Private review of an unexecuted draft. "
                        "Revise your proposal. This is not a user request or tool observation. " +
                        json.dumps(dict(proposal=proposal, feedback=feedback), ensure_ascii=False))]


def run_episode(spec, scenarios, config, clients, mode, *, reviewer=None, adapters, structured=False):
    """Same input and public/private split as workflow.run_episode. Supply a separate reviewer client."""
    wf = config["workflow"]
    if wf["method"] != "e3" or wf.get("fill_read_reply") or wf.get("routing_review"):
        raise ValueError("LiteMAS requires e3 without an additional reply filler or routing review")
    if Mode(mode) != Mode.ROUTING and reviewer is None:
        raise ValueError("Missing reviewer")
    route, screen = adapters
    control = Controller(config, mode, route, screen, reviewer)
    if structured and Mode(mode)!=Mode.PROGRESS:
        raise ValueError("SR requires Progress")
    control.structured = structured
    workers = dict(clients)
    pool = dict(config["expert_pool"])
    for role in ROUTED_ROLES:
        alias = "litemas_worker_" + role
        if alias in workers:
            raise ValueError("Reserved worker alias")
        workers[alias] = Worker(control, clients[pool[role]])
        pool[role] = alias
    models = dict(config["models"])
    for role in ROUTED_ROLES:
        models[pool[role]] = models[config["expert_pool"][role]]
    public, private = native.run_episode(spec, scenarios, dict(config, models=models, expert_pool=pool),
                                         workers, control)
    if control.withdrawn:
        public["termination_reason"] = "revision_limit"
        public["trajectory"][-1].pop("executor_error", None)
        public["trajectory"][-1]["withdrawn"] = True
    public["framework"] = dict(control.session.trace(),version="litemas-v2",sr=structured, checks=control.checks, usage=control.usage)
    # Dispatch failures may have no completed executor usage. Rebuild totals from received responses.
    usage = {k:v for k,v in public["usage"].items() if k.startswith("user_simulator_")}
    for group in control.usage.values():
        if group:
            _add(usage, group)
    public["usage"] = usage
    return public, private
