import csv,hashlib,json,collections,re,ast,math
from pathlib import Path
from collections import Counter,defaultdict
raw=Path('cases.jsonl').read_bytes()
C=[json.loads(x) for x in raw.decode('utf-8-sig').splitlines()]
U=list(dict.fromkeys(tuple(c['user']) for c in C))
I=[U.index(tuple(c['user'])) for c in C]
by=defaultdict(list)
for n,i in enumerate(I):by[i].append(n)
def ok(n):
 return [e for e in C[n]['events'] if not e['exception']]
def E(n):
 return [(e['name'],e['arguments'],e['output'],e.get('changed')) for e in ok(n)]
def A(n):return C[n]['answer'] or ''
def brief(start,stop):
 for i in range(start,stop):
  n=by[i][0]
  print(i,C[n]['group'],len(by[i]),' '.join(U[i]))
def examples(i):
 for n in by[i]: print(n,E(n),A(n))
def group(i):return C[by[i][0]]['group']
def wr(n):return [e for e in ok(n) if e.get('changed') or e['name'] in ('PlayMusic','SendEmail','EmailReminder','ModifyMeeting')]
def ts(n):return [e for e in ok(n) if e['name'] not in ('ToolSearcher','GetUserToken')]
def variants(i,fn=wr):
 d=defaultdict(list)
 for n in by[i]:
  p=tuple((e['name'],str(e['arguments'])) for e in fn(n))
  d[p].append(n)
 return d
def output(key):
 for n in range(len(C)):
  for e in ok(n):
   if e['name']==key:return n,e
mail=[13,33,35,111,231]
team=[8,81,160,206,240]
def token(n):
 d={e['output']['token']:e['arguments']['username'] for e in ok(n) if e['name']=='GetUserToken'}
 return d
def compact(n,e):
 a=e['arguments'].copy()
 if 'token' in a:a['token']=token(n).get(a['token'],'?')
 if 'health_data' in a:
  a['health_data']=tuple(sorted((x['name'].lower().replace(' ','_'),str(x['value'])) for x in a['health_data']))
 return e['name']+' '+','.join(str(v) for k,v in sorted(a.items()))
def key(n):return tuple(sorted(compact(n,e) for e in wr(n) if e['name']!='ModifyMeeting'))
P={}
for i in by:
 d=defaultdict(list)
 for n in by[i]:d[key(n)].append(n)
 P[i]=sorted(d.items(),key=lambda kv:-len(kv[1]))
def states(start,stop):
 for i in range(start,stop):
  if i in mail:continue
  if group(i)=='lookup' and not any(k for k,v in P[i]):continue
  print(i,*[str(j)+'('+str(len(v))+') '+'|'.join(k) for j,(k,v) in enumerate(P[i]) if k])
