from review import *
A=Path('.')
C=load(A/'cases.jsonl')
I={n:mapcase(c) for n,c in C.items()}
F={n:family[i] for n,i in I.items()}
def sub(k):
    for n,c in C.items():
        if F[n] in k.split() and not c['minefield'] and (c['delivered'] or c['group']=='state_change'):yield n,c
def show(k,mode=0):
    for n,c in sub(k):
        print(n,I[n],(' / '.join(str(t['text']) for t in c['delivered']) if mode==0 else spoken(c)))
def listtools(k):
    for n,c in sub(k):print(n,I[n],*[e['tool']+str(e['arguments']) for e in successful(c)])
import ast
def weather(n):
    c=C[n]
    for e in successful(c):
        if 'search_weather' not in e['tool']:continue
        a=e['arguments']
        o=ast.literal_eval(e['result'])
        t=o['min_temperature' if F[n]=='low' else 'current_temperature']
        yield a.get('days',0),o['name'],t,round(t*1.8+32,2),a.get('latitude'),a.get('longitude')
def wx(k,m=0):
    for n,c in sub(k):
        print(n,*dict.fromkeys(tuple(z[:4]) for z in weather(n)), (spoken(c) if m else c['delivered'][-1]['text']))
def rem(n):
    c=C[n]
    now=next((dt(e['result'])[5:19] for e in successful(c) if e['tool']=='get_current_timestamp'),None)
    hits=list(dict.fromkeys((r['content'].split()[-1], dt(r['creation_timestamp'])[5:19],dt(r['reminder_timestamp'])[5:19]) for e in successful(c) if e['tool']=='search_reminder' and e['result']!='None' for r in ast.literal_eval(e['result'])))
    return now,hits
def reminders(k):
    for n,c in sub(k):
        now,hits=rem(n)
        print(n,now,' '.join(z[0]+':'+z[1 if k=='tickets' else 2] for z in hits),spoken(c)[:450])
