"""Local policy-development proxy. Does not call any remote tool or implement ETP."""
import hashlib
import json
import re
from collections import Counter
from copy import deepcopy
from decimal import Decimal, InvalidOperation
from pathlib import Path
from unittest.mock import patch

from routerlab.apibank import episode, etp30, progress
from routerlab.apibank.validated import parse

DATA = Path(__file__).resolve().parents[1]/'validation/apibank_train100'


def load():
    manifest = json.loads((DATA/'manifest.json').read_bytes())
    for name, sha in manifest['files'].items():
        if hashlib.sha256((DATA/name).read_bytes()).hexdigest()!=sha:
            raise ValueError('Validation file changed: '+name)
    tasks = {r['id']:r for r in map(json.loads,(DATA/'tasks.jsonl').read_bytes().splitlines())}
    return tasks,json.loads((DATA/'catalog.json').read_bytes()),json.loads((DATA/'fixtures.json').read_bytes())


def tokens(x):
    text = re.sub(r'([a-z])([A-Z])',r'\1 \2',x).lower()
    return {w.rstrip('s') for w in re.findall('[a-z]+',text)
            if len(w)>1 and w not in 'api to for at in of and the is an on get find'.split()}


def search(bank,keywords):
    q=tokens(keywords)
    def score(t):
        name=tokens(t['name'])
        return 3*len(q&name)/max(1,len(name))**.5+len(q&tokens(t['description']))
    return [t for t in sorted(bank.values(),key=lambda t:(-score(t),t['name'])) if score(t)][:5]


def canon(value, kind):
    s=' '.join(str(value).casefold().split())
    if kind in ('integer','number','float','int'):
        n=Decimal(s)
        if not n.is_finite() or (kind in ('integer','int') and n!=n.to_integral_value()):
            raise ValueError('invalid number')
        return n
    if type(value) not in (str,int,float):
        raise ValueError('invalid scalar')
    return s


class Replay:
    def __init__(self,task,bank,fixture):
        self.user = task['initial']['user']
        self.visible = {t['name']:t for t in task['initial']['tools']}
        self.bank = bank
        self.calls = fixture['calls']
        self.done = set()
        self.answer = None
        self.history = []

    def view(self):
        return deepcopy(dict(user=self.user,tools=list(self.visible.values()),history=self.history,
                             actions_remaining=episode.ACTION_LIMIT-len(self.history)))

    def act(self, text):
        name=None
        args={}
        try:
            name,args=parse(text)
            if name=='Finish':
                if set(args)!={'answer'} or not isinstance(args['answer'],str) or not args['answer'].strip():
                    raise ValueError()
                self.answer=args['answer']
                return dict(name='Finish',answer=self.answer)
            if name not in self.visible:
                raise ValueError()
            if name=='ToolSearcher':
                if set(args)!={'keywords'} or not isinstance(args['keywords'],str):
                    raise ValueError()
                found=search(self.bank,args['keywords'])
                self.visible.update({t['name']:t for t in found})
                output=[t['name'] for t in found]
            else:
                params=self.visible[name]['input_parameters']
                j,call=next((j,c) for j,c in enumerate(self.calls) if c['name']==name)
                if set(args)!=set(call['arguments']) or not set(call['requires'])<=self.done:
                    raise ValueError()
                for k,v in args.items():
                    kind=params[k]['type']
                    if canon(v,kind)!=canon(call['arguments'][k],kind):
                        raise ValueError()
                self.done.add(j)
                output=deepcopy(call['output'])
            event=dict(name=name,arguments=args,output=output,exception=None)
        except (ValueError,InvalidOperation,StopIteration,KeyError):
            event=dict(name=name,arguments=args,output=None,exception='No observation available for this call.')
        self.history.append(event)
        return deepcopy(event)


def run(task,bank,fixture,backend,mode='jev'):
    """Run sequentially in a dedicated process. Only the public view reaches the backend."""
    env=Replay(task,bank,fixture)
    with patch.object(episode,'Environment',return_value=env):
        runner = progress if mode in progress.METHODS else etp30
        result=runner.run_episode(task['initial'],task['level'],backend,mode)
    result['proxy']=summarize(result,fixture)
    return result


def summarize(result,fixture):
    actions=[s['action'] for s in result['steps']]
    ok=[a['name'] for a in actions if a.get('output') is not None and a['name']!='ToolSearcher']
    expected=[c['name'] for c in fixture['calls']]
    return dict(reference_covered=set(ok)==set(expected),repeat_success=len(ok)-len(set(ok)),
                finish=bool(result['answer']),unmatched=sum(bool(a.get('exception')) for a in actions))


def call_text(name,args):
    return '['+name+'('+', '.join(k+'='+repr(v) for k,v in args.items())+')]'


def check():
    tasks,banks,fixtures=load()
    assert len(tasks)==len(fixtures)==100 and set(tasks)==set(fixtures)
    totals=Counter()
    for uid,t in tasks.items():
        f=fixtures[uid]
        e=Replay(t,banks.get(str(t['level']),{}),f)
        for j,c in enumerate(f['calls']):
            if t['level']>1:
                hit=e.act(call_text('ToolSearcher',dict(keywords=f['search'][j])))
                assert c['name'] in hit['output'],(uid,c['name'],hit)
                totals['search']+=1
            wrong={**c['arguments'],'_bad_key':0}
            assert e.act(call_text(c['name'],wrong))['exception'] and j not in e.done
            e.history.pop()
            wrong=dict(c['arguments'])
            wrong[next(iter(wrong))]='NO_MATCH_98'
            assert e.act(call_text(c['name'],wrong))['exception'] and j not in e.done
            e.history.pop()
            out=e.act(call_text(c['name'],c['arguments']))
            assert out['output']==c['output'],(uid,c['name'],out)
            totals['verified_calls']+=1
        assert len(e.history)<10 and len(e.done)==len(f['calls'])
        totals['tasks']+=1
    print(dict(totals))


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    check()
