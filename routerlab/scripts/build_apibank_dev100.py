"""Build curated API-Bank training episodes for offline policy development."""
import ast
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

from routerlab.apibank.validated import parse

BASE = Path(__file__).resolve().parents[1]
ROOT = BASE/'runs/apibank'
DATA = ROOT/'training-data'
OUT = BASE/'validation/apibank_train100'
TEST = BASE/'manifests/apibank_etp_s42_242.json'
REV = '12e8158b7628c168f07e8f31fbbe3445e99f44cf'
SHA = ['b2c6b416452636b167ea3671a563c48b26c2d91f9e7d9aff7d967a74b5be1ac7',
       'e0cca75bb396ac0156990019f1891566b3cd72c34fd9383fe6539382f850f92c',
       'aa939e699246ad73357b6f9b2dffe84463a75f350796303bdd0a0ae51e8a3964']


def digest(b):
    return hashlib.sha256(b).hexdigest()


def dump(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, allow_nan=False)


def norm(s):
    return ' '.join(re.findall(r'\w+',s.casefold()))


def key(s):
    return re.sub('[0-9]+','N',norm(s))


def schema(v):
    if isinstance(v,str):
        name, desc, inp, out = re.fullmatch(
            r'API: (.+?) \| Description: (.*?) \| Input parameters: (.*?) \| Output result: (.*)',v).groups()
        return dict(name=name,description=desc,input_parameters=ast.literal_eval(inp),
                    output_parameters=ast.literal_eval(out))
    if 'apiCode' in v:
        return dict(name=v['apiCode'],description=v['description'],input_parameters=v['parameters'],
                    output_parameters=v['response'])
    return {k:v[k] for k in ('name','description','input_parameters','output_parameters')}


def decode(s):
    try:
        return json.loads(s)
    except ValueError:
        return ast.literal_eval(s)


def extract(level,i,r):
    head, hist = r['input'].split('\nUser: ',1)
    tools = [schema(json.loads(x)) for x in head.strip().splitlines()]
    users = []
    calls = []
    search = []
    for line in ('User: '+hist).splitlines():
        if line.startswith('User: '):
            users.append(line[6:].split('TIME:')[0].strip())
        elif line.startswith('API-Request: '):
            raw,out = line[13:].split('->',1)
            name,args = parse(raw.strip())
            result = decode(out)
            if name == 'ToolSearcher':
                tools.append(schema(result))
                search.append(args['keywords'])
                continue
            if not result or not isinstance(result,(list,dict)) or not all(
                    type(v) in (str,int,float) for v in args.values()):
                return
            sc = next(t for t in tools if t['name']==name)
            if set(args)!=set(sc['input_parameters']):
                return
            evidence = norm(' '.join(users)+' '+' '.join(dump(c['output']) for c in calls))
            if any(not norm(str(v)) or norm(str(v)) not in evidence for v in args.values()):
                return
            calls.append(dict(name=name,arguments=args,output=result))
        elif line.strip() and not line.startswith(('AI: ', 'Generate AI Response:')):
            return
    if not calls or len(calls)>3 or len(users)>3 or not users or len(set(users))!=len(users):
        return
    if level>1 and len(search)!=len(calls):
        return
    if level==1 and len(tools)<2:
        return
    text=' '.join(users)
    if not text.isascii() or len(text)>480 or len(dump(calls))>2300 or not any(c['arguments'] for c in calls):
        return
    if len({t['name'] for t in tools})!=len(tools) or len({c['name'] for c in calls})!=len(calls):
        return
    if re.search(r'password|@|credit card|my phone|social security|tomorrow|yesterday|next week|last week|my address',text,re.I):
        return
    if any(not re.fullmatch('[a-zA-Z][a-zA-Z0-9_]*',t['name']) for t in tools):
        return
    return dict(id=f'T{level}-{i:04}',level=level,row=i,users=users,tools=tools,calls=calls,search=search,
                response=r['output'],sha256=digest(dump(r).encode()))


def candidates():
    for lv in (1,2,3):
        b=(DATA/f'lv{lv}-train.json').read_bytes()
        if digest(b)!=SHA[lv-1]:
            raise ValueError('Check training data revision')
        for i,r in enumerate(json.loads(b)):
            if not r['output'].startswith('AI:'):
                continue
            try:
                candidate = extract(lv,i,r)
            except (ValueError,KeyError,AttributeError,StopIteration,TypeError,SyntaxError):
                continue
            if candidate:
                yield candidate


def tests():
    level3=json.loads((ROOT/'level-3.json').read_bytes())
    for ep,meta in json.loads(TEST.read_bytes()).items():
        f=meta['source']
        if ep.startswith('L3'):
            yield ep,[level3[int(f.split('#')[1])]['requirement']]
        else:
            rows=map(json.loads,(ROOT/'upstream/api-bank/lv1-lv2-samples'/f).read_bytes().splitlines())
            yield ep,[x['text'] for x in rows if x['role']=='User']


# Curated row indexes in the pinned files, zero based. Never sample a prefix twice.
SELECTION = {1: '3761 4405 5300 5439 5350 3463 4808 4147 4234 3850 5756 5791 5563 4268 3676 4722 4262 4817 3635 5936 5727 4852 5597 5141 4859 3682 3756 4121 4776 4181 3929 4024 4785 6059 3282 5442 3568 5490 5810 4159 4942 3504 3813 3922 6042 3481 4836 5764 3294 3338 3349 6069 3434 3527 3599 3606 3944 3989 4109 4138 4256 4386 4719 4481 4574 4622',
             2: '7085 8062 6434 8377 7315 8119 8737 6575 9216 6804 7344 7152 8446 7435 6675 8214 9044',
             3: '1115 1154 1133 1082 1126 1165 1138 1100 1210 1014 1179 1099 1054 1176 1162 1052 1006'}
# Dependencies refer to earlier calls with output needed or an ordered state transition.
PREDECESSORS = {
    'T1-5300': {2:[1]}, 'T1-5439': {1:[0],2:[1]}, 'T1-5350': {2:[1]},
    'T1-3463': {1:[0]}, 'T1-5597': {1:[0]}, 'T1-4859': {1:[0]},
    'T2-8062': {1:[0]}, 'T2-9216': {1:[0]},
    **{'T3-'+i:{1:[0]} for i in '1154 1133 1082 1126 1138 1100 1210 1014'.split()}
}


def put(name, text):
    path=OUT/name
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(text.encode('utf8'))


def build():
    wanted={f'T{lv}-{i}' for lv,idx in SELECTION.items() for i in idx.split()}
    chosen=sorted((a for a in candidates() if a['id'] in wanted), key=lambda a:a['id'])
    assert len(chosen)==len(wanted)==100
    prompts = [key(' '.join(a['users'])) for a in chosen]
    first = {key(a['users'][0]) for a in chosen}
    test = dict(tests())
    assert len(first)==len(set(prompts))==100 and len(test)==242
    test_keys = {key(' '.join(u)) for u in test.values()}
    assert not set(prompts)&test_keys and not first&{key(u[0]) for u in test.values()}
    def grams(s):
        return {s[i:i+3] for i in range(len(s)-2)}
    comparison = [(ep,grams(key(' '.join(us)))) for ep,us in test.items()]
    similarities = []
    for a,p in zip(chosen,prompts):
        g=grams(p)
        score,ep=max((len(g & other)/len(g | other),ep) for ep,other in comparison)
        similarities.append((score,a['id'],ep))
    assert max(similarities)[0] < .8
    tasks,fixtures,inventory = [],{},[]
    catalog={2:{},3:{}}
    for a in chosen:
        uid,lv=a['id'],a['level']
        tools=a['tools']
        if lv>1:
            for tool in tools[1:]:
                assert tool['name'] not in catalog[lv]
                catalog[lv][tool['name']]=tool
            tools=tools[:1]
        tasks.append(dict(id=uid,level=lv,initial=dict(user=a['users'],tools=sorted(tools,key=lambda t:t['name']))))
        calls=a['calls']
        for j,c in enumerate(calls):
            c['requires']=PREDECESSORS.get(uid,{}).get(j,[])
        fixtures[uid]=dict(calls=calls,search=a['search'])
        inventory.append(dict(id=uid,level=lv,file=f'lv{lv}-train.json',index=a['row'],
                              user_turns=len(a['users']),calls=len(calls),sha256=a['sha256']))
    put('tasks.jsonl',''.join(dump(t)+'\n' for t in tasks))
    put('fixtures.json',dump(fixtures)+'\n')
    put('catalog.json',dump(catalog)+'\n')
    put('index.csv',','.join(inventory[0])+'\n'+''.join(','.join(map(str,r.values()))+'\n' for r in inventory))
    meta=dict(revision=REV,source='https://huggingface.co/datasets/liminghao1630/API-Bank/tree/'+REV+'/training-data',
              source_hashes=SHA,test_hash=digest(TEST.read_bytes()),test_size=len(test),
              max_char_trigram_jaccard=max(similarities),normalized_duplicates=0,
              levels=Counter(t['level'] for t in tasks),calls=Counter(r['calls'] for r in inventory),
              files={f:digest((OUT/f).read_bytes()) for f in ('tasks.jsonl','fixtures.json','catalog.json','index.csv')})
    put('manifest.json', json.dumps(meta,indent=2,sort_keys=True)+'\n')
    print(meta)


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    build()
