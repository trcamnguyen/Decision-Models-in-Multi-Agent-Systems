from collections import defaultdict,Counter
from pathlib import Path
import json,re,csv,hashlib,math
from datetime import datetime
def read():
 return [json.loads(s) for s in Path('cases.jsonl').read_text(encoding='utf-8-sig').splitlines()]
D=read()
T=defaultdict(list)
for x in D:T[tuple(x['user'])].append(x)
T=list(T.values())
def valid(x):return [e for e in x['events'] if e['exception']==None and e['name']!='ToolSearcher']
def writes(x):return [e for e in valid(x) if e.get('changed')]
def ct(x):return tuple(e['name'] for e in valid(x))
def each(ids=None):
 for i in (range(len(T)) if ids is None else ids):
    for j,x in enumerate(T[i]):yield 100*i+j,x
def q(n):return T[n//100][n%100]
def show(ids,fn=lambda x:x['answer'],sel=lambda x:True):
 uq=defaultdict(list)
 for n,x in each(ids):
    if sel(x):uq[str(fn(x))].append(n)
 for line,nums in uq.items():print(','.join(map(str,nums)),line)
def ev(x):
 return [(e['name'],e['arguments'],e['output'],e.get('changed')) for e in valid(x)]
if __name__=='__main__':
 print(len(D),len(T),Counter(len(a) for a in T))
 print(Counter((e['name'],e.get('changed')) for x in D for e in valid(x)))
 for i,xs in enumerate(T):print(i,xs[0]['group'][:2],xs[0]['user'][0][:115])
g={
'hotel':[1,4,84,96,99,110],
'bank':[12,40,48,62,79,191,212],
'delete':[5,50,94,113,114,126,133,148,151,210,213,236],
'personal':[2,27,78,80,175],
'register':[15,36,45,117,174,214],
'password':[23,98,163,216,229],
'reset':[41,53,77,165],
'book':[13,142,204],
'cancel':[6,26,71,73,89,116,140,176,190],
'modify':[19,22,70,95,112,118,127,161,178,200,233],
'health':[10,33,63,65,68,86,104,155,170,171],
'meetingmail':[9,16,18,228,238],
'org':[120,145,167,197,208],
'agenda':[20,25,31,90,100,135,136,160,164,209,221],
'meeting':[124,139,192],
'alarm':[3,131,146,180,184,198,219,220,223,227,235],
'reminder':[0,39,57,58,105,108,187,196,199,231],
'scene':[42,81,85],
'sim':[37,49,72,230],
'likes':[7,123,183,207,237],
'movie':[47,51,87,156,225],
'weather':[24,30,52,56,67,107,109,115,158,239],
'eat':[74,93,102,119,143],
'lookup':[11,21,28,29,32,35,43,44,54,101,130,132,137,138,150,153,159,162,172,193,194,202,217,222,224,226,241],
'metrics':[82,182,211,215],
'stock':[88,106,129,149,173,181,185,186],
'balance':[46,75,91,121,122,234],
'math':[69,76,103,157,168,203],
'date':[14,38,111,141,195],
'med':[60,64,66,92,134,152,166,169,177,179,205,218,232],
'history':[61,83,97,128,144,240],
'misc':[8,17,34,55,59,125,147,154,188,189,201,206]}
def ids(s):return [i for key in s.split() for i in g[key]]
def goal(i):return ' '.join(T[i][0]['user'])
def audit(keys,fn=ev):
 for i in ids(keys):
  print(i,goal(i))
  c=Counter(str(fn(x)) for x in T[i])
  for a,num in c.most_common(6):print(' ',num,a[:280])
  if len(c)>6:print('...',len(c))
def writeargs(x):return [(e['name'],e['arguments']) for e in writes(x)]
def ans(x):return x['answer'] or ''
def eout(x):return [e['output'] for e in valid(x)]
