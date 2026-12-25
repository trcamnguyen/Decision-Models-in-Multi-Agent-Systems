from judge import *
assert len(C)==len({c['case'] for c in C})==4840 and len(U)==242
assert all(len(v)==20 for v in by.values())
assert all(c['group']==group(I[n]) for n,c in enumerate(C))
assert all(not e.get('changed') for c in C for e in c['events'] if e['exception'])
out=[]
for n,c in enumerate(C):
 i=I[n]
 p,r=judge(n)
 assert p in (0,1) and r.strip() and not re.search(r'@|\d{5,}',r)
 if p:
  if group(i)=='lookup':assert not wr(n)
  if i in stateonly or i in required:assert wr(n)
  if i not in stateonly:assert A(n).strip()
  if i==226:assert 'eczema' in A(n).lower()
  for e in wr(n):
   assert e.get('changed') or e['name'] in ('EmailReminder','SendEmail','PlayMusic')
   if e['name']=='AppointmentRegistration' and re.search(r'\b\d{7,9}\b',A(n)):assert e['output'] in A(n)
   if e['name']=='RegisterUser' and 'token' in A(n).lower() and n!=1316:assert e['output']['token'] in A(n)
   if e['name']=='BookHotel' and 'id' in A(n).lower():assert str(e['output']) in A(n)
 out.append([c['case'],str(p),r])
assert Path('cases.jsonl').read_bytes()==raw
with open('ballot.csv','x',encoding='utf-8',newline='') as f:
 writer=csv.writer(f)
 writer.writerow(['case','pass','reason'])
 writer.writerows(out)
with open('ballot.csv',encoding='utf-8',newline='') as f:
 reader=csv.reader(f)
 assert next(reader)==['case','pass','reason'] and list(reader)==out
print('Verified entries',len(out),'across',len(by),'requests.')
