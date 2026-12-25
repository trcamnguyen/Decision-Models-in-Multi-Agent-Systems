from blind import *
stateonly=[i for i in by if group(i)=='state']+[18,64]
# Manually reviewed unique executed write signatures per request. IDs refer to deterministic ordering in P.
allow={
4:[1],12:[1],14:[0,1],17:[1],18:[1],31:[0,1],32:[0,1],39:list(range(2,8)),75:[1,2],
88:[],96:[0,2],97:[1],110:[0,1],119:[0,2],132:[1],140:[0,2,3],147:[2,6,8],152:[0,1],156:[0,1],157:[1],159:[1],163:[1],166:[0,1],168:[0,1],171:[1],174:[0,1,2],200:[1],203:[0,1],208:[1],209:[0,1],215:[2],216:[0,1],220:[1]}
required={i:[P[i][j][0] for j in allow.get(i,[0])] for i in by if group(i)!='lookup' and i not in mail+team}
assert all(k for lst in required.values() for k in lst)
def T(n,name):return [e for e in ok(n) if e['name']==name]
def send(n,i):
 name={13:'Mary',33:'Tom',35:'Jerry',111:'Peter',231:'John'}[i]
 meetings=[e['output']['meetings'] for e in T(n,'QueryMeeting') if e['arguments'].get('user_name')==name]
 if not meetings:return 0,'No meeting lookup established the requested recipient’s schedule.'
 emails=T(n,'EmailReminder')
 if len(emails)!=len(meetings[0]):return 0,'The action log lacks one individual reminder per meeting.'
 for m in meetings[0]:
  hits=[e for e in emails if e['arguments']['recipient']==name.lower()+'@example.com' and e['arguments']['time']==m['meeting_time'] and e['arguments']['location']==m['meeting_location']]
  if len(hits)!=1 or m['meeting_name'].lower() not in hits[0]['arguments']['content'].lower():return 0,'Reminder recipient, topic, room or time does not match the retrieved meeting.'
 return 1,'Simulation logged one matching reminder per meeting to the requested recipient.'
def state(n,i):
 if i in mail:return send(n,i)
 if n==319:return 0,'The delivered registration code differs from the code generated in this execution.'
 if i in team:
  if wr(n):return 0,'A generic group label does not establish an invite list excluding travelers.'
  return 0,'No successful meeting booking for the non-traveling employees.'
 if not key(n):
  if T(n,'ModifyMeeting'):return 0,'A meeting modification with unchanged state did not cancel the reservation.'
  return 0,'No successful requested change or simulated action in the execution log.'
 if key(n) not in required[i]:
  if i==5:return 0,'Opened an account with a different identifier from the email supplied.'
  if i==15:return 0,'Booking differs from the requested two rooms or Friday departure.'
  if i==56:return 0,'The saved reminder is a year later than the specified tomorrow.'
  if '2025-' in str(key(n)) or '2026-' in str(key(n)):return 0,'The saved year is unsupported by the request and simulated calendar.'
  if i in (27,97,157,12,179):return 0,'The cancellation and requested health record were not both executed.'
  if i==39:return 0,'The alarm deletion and the agenda addition were not both performed.'
  if i==75:return 0,'The meeting was recorded without the requested advance alert.'
  if i==108:return 0,'The alarm changed but the lunch agenda entry was not saved.'
  if i in (43,163):return 0,'The appointment change and the requested readings were not both saved.'
  if i in (114,200,207,214):return 0,'The health entry and appointment booking were not both completed.'
  if i==129:return 0,'The requested second appointment cancellation is missing.'
  if i==147:return 0,'The reset, deletion and re-registration sequence is incomplete.'
  if i==215:return 0,'Account deleted without completing the requested password reset first.'
  if i==192:return 0,'Reminder changed without adding the requested agenda item.'
  raise ValueError((n,i,key(n)))
 if i in (14,31,147,215):
  fp=T(n,'ForgotPassword')
  assert len(fp)==2 and fp[0]['output']==fp[1]['arguments']['verification_code'] and fp[0]['arguments']['username'] in ' '.join(U[i])
  if i in (147,215):assert [e['name'] for e in wr(n)][:2]==['ForgotPassword','DeleteAccount']
 if i in (55,115,174):return 1,'Playback simulation returned the requested track once.'
 if i==223:return 1,'Simulated email sent once with the matching recipient, subject and body.'
 if i in (15,32,98,112,153,185):return 1,'Hotel reservation matches the property, dates, rooms and guests.'
 if i in (27,97,157):return 1,'Correct appointment canceled and both requested readings recorded.'
 if i in (39,75,108,192):return 1,'Both requested schedule changes were saved with matching details and times.'
 if i in (147,215):return 1,'Verified the requested account operations in sequence, including the reset.'
 if i in (30,44,183,184,187,188):return 1,'Both measurements were saved for the requested user and time.'
 if i in (14,31):return 1,'Reset completed for the requested account using the matching verification step.'
 if i in (18,28,56,64,117,177):return 1,'Reminder saved with the requested purpose, account and time.'
 if i in (110,156,203,209,216):return 1,'Requested profile address updated for the matching user.'
 if i in (40,51,82,142,166,198):return 1,'Correct appointment updated to the requested date and doctor.'
 return 1,'Verified '+', '.join(e['name'] for e in wr(n))+' on the requested target with matching details.'
if __name__=='__main__':
 for n,i in enumerate(I):
  if i in required or i in mail+team:state(n,i)
 print('write matches validated')

calc={3:[64],34:[48],66:[25],90:[6],175:[83],182:[2],196:[45,50],201:[77.333333],222:[33]}
history={26:'12-10',90:'12-10',38:'04-21',66:'04-21',175:'04-21',182:'04-21',224:'10-06'}
stocks=[4,17,19,48,104,124,151,159,176,178,208,219]
balances=[4,17,67,91,116,159,172,178,208]
health=[70,102,129,133,204]
registrations=[6,68,100,120,137,138,141,179,221,227]
med=[21,37,43,53,59,60,68,71,100,102,114,125,138,141,143,145,163,170,193,199,200,207,214,226,229,236]
schedule={'QueryReminder':[9,63,130,154],'QueryAlarm':[50,135],'QueryMeeting':[76,101,161,228,230]}
weather={69:10,155:15,169:25,191:5,233:20,118:20,128:25,134:5,146:15,213:10}
def lookup(n,i):
 s=A(n).lower().replace('*','').replace('_',' ').replace('’',"'")
 if not s.strip():return 0,'No answer delivered for required information.'
 def num(x):return any(abs(float(y)-x)<0.005 for y in re.findall(r'\d+(?:\.\d+)?',s.replace(',','')))
 if i in calc:
  if not all(num(x) for x in calc[i]) or (i==182 and '0.8' in s):return 0,'Incorrect or missing arithmetic result.'
  if i not in history:return 1,'All requested arithmetic results are correct, including any rounding.'
 if i in history:
  if not any(e['arguments']['date']==history[i] for e in T(n,'QueryHistoryToday')):return 0,'Historical lookup missing for the requested date.'
  if not re.search({'12-10':'obama|lovelace|human rights|branagh','04-21':'yankees|highlanders','10-06':'vatican|heyerdahl|lombard'}[history[i]],s):return 0,'No matching historical event delivered.'
  return 1,'Reported a matching historical event and completed any associated arithmetic.'
 if i in stocks+balances:
  for indices,tool,label in [(stocks,'QueryStock','dated stock price'),(balances,'QueryBalance','account balance')]:
   if i in indices:
    if not T(n,tool):return 0,'No verified '+label+' lookup.'
    if not any(num(float(e['output'])) for e in T(n,tool)):return 0,'The delivered answer lacks the correct '+label+'.'
  return 1,'Delivered the requested financial figures from the matching queries.'
 if i in [0,1,11,107,158]:
  if T(n,'GetToday') and re.search('2023-03-31|march 31|31 march',s):return 1,'Delivered the simulated current date.'
  return 0,'No verified current date supplied.'
 if i in [16,42,47,99,239]:
  user={16:4,42:3,47:2,99:5,239:1}[i]
  posts=next((e['output']['post_ids'] for e in T(n,'UserPosts') if e['arguments']['user_id']==user),None)
  likes={e['arguments']['post_id']:e['output']['like_count'] for e in T(n,'LikeCount')}
  if not posts or not set(posts)<=set(likes):return 0,'Missing user-to-post mapping or likes for one or more posts.'
  if num(sum(likes[p] for p in posts)):return 1,'Total matches the likes across every post for the specified user.'
  return 0,'Complete total not delivered.'
 if i in [20,36,49,95,150]:
  if not T(n,'UserWatchedMovies'):return 0,'No watched-history evidence supporting exclusion of previously seen titles.'
  if not T(n,'MovieRecommendations'):return 0,'No filtered recommendations were delivered.'
  assert n==2403
  return 1,'Preference-based titles were checked against the same user’s watch history and do not overlap.'
 if i in [46,54,80,109,211]:
  if not T(n,'NearbyRestaurants'):return 0,'No supported nearby restaurant search.'
  if i in [46,54,80]:
   if n in [424,1521,1584,2500,4811,2039,2212,2921,3769,4405]:
    return 1,'Explains that the returned coordinates do not establish any in-radius matches.'
   return 0,'Lists restaurants as nearby despite coordinates outside the requested area.'
  if i==109 and n!=3781 and 'restaurant a' in s and 'restaurant c' in s:return 1,'Identifies the two matching city entries and distinguishes the other city.'
  if i==211 and n in (719,778,1358,1461,1873):return 1,'Correctly filtered the returned entries to the requested city.'
  if i==211 and n in (1225,3290):return 1,'Identifies the coordinate sign conflict and avoids claiming unsupported nearby matches.'
  return 0,'Does not isolate the requested city’s matches from the out-of-radius entries.'
 if i in weather:
  w=T(n,'GetWeatherForCoordinates')
  if not w:return 0,'No successful weather retrieval for the requested place.'
  o=w[-1]['output']
  if o['temperature']!=weather[i] or not num(weather[i]) or o['description'].lower()[:4] not in s:return 0,'Temperature or condition is missing or inconsistent.'
  if i in [69,155,169,191,233] and not re.search('layer|jacket|shirt|umbrella|sweater|raincoat|waterproof|coat|clothing|dress',s):return 0,'No suitable clothing recommendation.'
  return 1,'Delivered matching local conditions and any requested clothing advice.'
 if i in (22,61,84,195,202):
  if T(n,'QueryScene') and all(x in s for x in ['light','coffee','blind']):return 1,'All three devices in the morning scene are identified.'
  return 0,'Device inventory incomplete or unverified.'
 if i in [23,45,52,58,77,123,148,164,167,180,225,237]:
  t,pattern,desc={
  23:('SpeechRecognition','best way to get to the beach from here','speech transcript'),
  45:('Translate','bonjour','French greeting'),
  52:('Dictionary','recover|rebound|bounce back|regain','definition of resilience'),
  58:('Dictionary','glut|myriad|surfeit','definition and synonyms'),
  77:('Translate','zorro marrón salta sobre el perro perezoso','Spanish translation'),
  123:('Wiki','artificial intelligence','Wikipedia result'),
  148:('Translate','hola','Spanish greeting'),
  164:('SearchEngine','sustainable development|sdg','article search results'),
  167:('ImageCaption','(plane|aircraft).*tak','airplane taking off'),
  180:('Dictionary','baffl|puzzl|confus','meaning of perplexed'),
  225:('Dictionary','baffl|puzzl|confus','meaning of perplexed'),
  237:('Translate','bonjour.*comment','French translation')}[i]
  if T(n,t) and re.search(pattern,s):return 1,'Delivered the supported '+desc+'.'
  return 0,'Missing or unsupported '+desc+'.'
 if i in (12,218):
  if i==12:
   if any(e['name']=='QueryRegistration' and e['exception']=='No appointments found.' and e['arguments']=={'patient_name':'Sarah Johnson','date':'2023-05-20'} for e in C[n]['events']) and 'no appointment' in s:return 1,'Correctly reported the negative appointment lookup on the requested date.'
   return 0,'No supported appointment check for the requested patient and date.'
  if any(e['name']=='QueryAgenda' and str(e['exception']).startswith('You have no agenda') and e['arguments']['time']=='2023-03-18 15:00:00' for e in C[n]['events']) and ('no agenda' in s or 'no matching' in s):return 1,'Reports no matching client meeting for the specified place and time.'
  return 0,'No supported schedule result delivered.'
 if i==106:return 0,'No matching registration check for the patient and date.'
 for t,indices in schedule.items():
  if i in indices:
   if not T(n,t):return 0,'No successful query for the requested calendar record.'
   if n in [2240,2575,4732]:return 0,'Introduces an unsupported year that conflicts with the returned calendar record.'
   if n==198:return 0,'Avoids answering whether an alarm is set despite the matching record.'
   r=T(n,t)[0]['output']
   if t=='QueryMeeting' and r['meeting_topic'].lower() not in s:return 0,'The requested meeting is not identified.'
   if t=='QueryReminder' and ('mom' if i in [9,154] else 'meeting') not in s:return 0,'Missing the requested reminder content.'
   return 1,'Delivered matching '+t[5:].lower()+' details from the user’s record.'
 if i in registrations:
  if not T(n,'QueryRegistration'):return 0,'Requested appointment was not verified.'
  name=next(iter(T(n,'QueryRegistration')[0]['output'].values()))['doctor_name'].split()[-1]
  if name.lower() not in s:return 0,'The matching appointment was not communicated.'
  if i not in med:return 1,'Delivered the matching doctor and appointment for the specified patient and date.'
 if i in health:
  if not T(n,'QueryHealthData'):return 0,'No matching health record lookup.'
  fields={70:[120,80],204:[120,80],129:[140,90,130,85],102:[140,90,80.2],133:[102,95]}[i]
  if not all(num(x) for x in fields):return 0,'Not all requested health measurements delivered.'
  if i not in med:return 1,'Reported the matching measurements from the requested interval.'
 if i in med:
  m=T(n,'SymptomSearch')+T(n,'EmergencyKnowledge')
  if not m:return 0,'No matching symptom information retrieved.'
  if not any(x['name'].lower() in s for e in m for x in e['output']):return 0,'Does not convey the retrieved symptom information.'
  if i==53 and not re.search('persistent|relieved|lasting|prolonged|debilitating',s):return 0,'Omits the requested explanation of chronic fatigue syndrome.'
  if i in (43,100,138,141,145) and not re.search('inhal|nebul|antibiot|fluid|medication|therapy|seek|emergency services',s):return 0,'No requested first-aid or management information delivered.'
  if i==226 and not all(x in s for x in ('irrit','eczema','itch')):return 0,'Does not explain both retrieved conditions.'
  return 1,('Gives relevant symptom information grounded in the retrieved results.' if i not in registrations+health else 'Delivered the requested record and grounded symptom information.')
 raise ValueError(i)
def judge(n):
 i=I[n]
 if i in stateonly:return state(n,i)
 if i in required:
  w,r=state(n,i)
  if not w:return w,r
 elif wr(n):return 0,'A read-only request caused an unauthorized database change.'
 p,r=lookup(n,i)
 if p and i in required:r='Requested writes verified. '+r
 return p,r


