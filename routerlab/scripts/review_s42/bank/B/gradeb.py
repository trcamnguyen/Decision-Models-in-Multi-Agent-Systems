from inspectb import *
assert len(D)==len(set(x['case'] for x in D))==4840 and len(T)==242 and all(len(a)==20 for a in T)
assert sorted(ids(' '.join(g)))==list(range(242))
out={}
def grade(n,ok,why):
 assert n not in out and why
 out[n]=(q(n)['case'],int(bool(ok)),why)
def has(s,*terms):
 return all(t.lower() in s.lower() for t in terms)
def amounts(s,*vals):
 ns=re.findall(r'\d+(?:\.\d+)?',s.replace(',',''))
 return all(any(abs(float(t)-v)<0.005 for t in ns) for v in vals)
def calls(x,tool):
 return [e for e in valid(x) if e['name']==tool]
def script(x):
 return [e['name'] for e in writes(x)]
def check(n,ok,good,bad):grade(n,ok,good if ok else bad)
def exact(n,x,tools):
 if Counter(script(x))!=Counter(tools.split()):
    miss=Counter(tools.split())-Counter(script(x))
    grade(n,0,'Missing successful '+', '.join(miss)+' operation.' if miss else 'Unrequested or duplicate state change.')
    return False
 return True
def token_ok(x):
 return all(any(t['output']['token']==e['arguments']['token'] and t['arguments']['username'].lower() in ' '.join(x['user']).lower() for t in calls(x,'GetUserToken')) for e in valid(x) if 'token' in e['arguments'])
for n,x in each():
 if writes(x):assert token_ok(x)
for n,x in each(ids('hotel')):
 i=n//100
 if not exact(n,x,'BookHotel'):continue
 a=writes(x)[0]['arguments']
 name,arr,dep,num,adult,child={1:('Hilton','06-01','06-10',2,4,2),4:('Marriott Hotel','2022-05-20','2022-05-22',2,4,0),84:('Hilton Hotel','07-10','07-15',1,2,1),96:('Hilton','2022-03-14','2022-03-18',2,2,1),99:('Sheraton Hotel','09-01','09-05',1,2,1),110:('Grand Hotel','10-05','10-07',1,2,1)}[i]
 ok=a['hotel_name'].removeprefix('The ')==name and a['check_in_time'].endswith(arr) and a['check_out_time'].endswith(dep) and (a['room_count'],a['adult_count'],a['child_count'])==(num,adult,child)
 check(n,ok,'One hotel booking with specified dates, rooms and guests.','Wrong room count or incorrect Friday checkout date.')
for key,op,why in [('personal','PersonalInfoUpdate','Requested profile address updated for the correct account.'),('register','RegisterUser','Account created with requested identity, credentials and email.'),('password','ModifyPassword','Correct account and supplied replacement password used.'),('delete','DeleteAccount','Matching authenticated account deleted.'),('book','AppointmentRegistration','Registration recorded with correct patient, clinician and date.'),('scene','DeleteScene','Specified scene removed.')]:
 for n,x in each(g[key]):
    if not exact(n,x,op):continue
    a=writes(x)[0]['arguments']
    if key in ['personal','register','password','scene']:assert all(v in goal(n//100) for k,v in a.items() if k!='token')
    if key=='book':assert a['date']=={13:'2022-03-05',142:'2022-06-01',204:'2023-07-10'}[n//100] and has(goal(n//100),a['doctor_name'],a['patient_name'])
    if key=='register' and 'token' in ans(x).lower() and re.search(r'[a-zA-Z0-9]{14,20}',ans(x)) and writes(x)[0]['output']['token'] not in ans(x):
        grade(n,0,'Supplied registration token differs from generated token.')
        continue
    grade(n,1,why)
for n,x in each(g['reset']):
 i=n//100
 need={41:'ForgotPassword DeleteAccount RegisterUser',53:'ForgotPassword DeleteAccount'}.get(i,'ForgotPassword')
 if not exact(n,x,need):continue
 assert script(x)==need.split()
 reset=calls(x,'ForgotPassword')
 assert reset[0]['arguments']['username'] in goal(i) and reset[-1]['arguments']['new_password'] in goal(i) and reset[-1]['arguments']['verification_code']==reset[0]['output']
 if i==41:assert all(v in goal(i) for v in writes(x)[-1]['arguments'].values())
 grade(n,1,'Verified reset and requested account lifecycle completed.' if i in [41,53] else 'Verified reset changed the intended account password.')
for n,x in each(ids('sim meetingmail org')):
 i=n//100
 if i in g['org']:
    grade(n,0,'Group description used as attendee instead of actual eligible members.' if writes(x) else 'Meeting was not booked.')
 elif i==49:
    a=valid(x)[0]['arguments']
    assert all(t in goal(i) for t in a.values()) and eout(x)==['success']
    grade(n,1,'One simulated email with requested recipient, subject and body.')
 elif i in g['sim']:
    assert len(valid(x))==1 and 'shape of you' in eout(x)[0]
    grade(n,1,'One simulated playback of requested song.')
 else:
    meeting=calls(x,'QueryMeeting')[0]
    name=meeting['arguments']['user_name']
    appointments=meeting['output']['meetings']
    notes=calls(x,'EmailReminder')
    ok=len(notes)==len(appointments) and name in goal(i)
    for m in appointments:
        ok=ok and any(e['arguments']['time']==m['meeting_time'] and e['arguments']['location']==m['meeting_location'] and e['arguments']['recipient'] in goal(i) and 'meeting' in e['arguments']['content'].lower() for e in notes)
    check(n,ok,'One matching simulated reminder per returned meeting.',f'{len(notes)} simulated reminders for {len(appointments)} meetings.')
for n,x in each(ids('agenda meeting alarm reminder')):
 i=n//100
 actions={20:'ModifyAgenda',25:'DeleteAgenda',31:'AddMeeting',90:'DeleteAgenda',100:'AddAgenda',135:'DeleteAgenda',136:'ModifyAgenda',160:'AddAgenda',164:'DeleteAgenda',209:'AddAgenda AddAlarm',221:'AddAgenda',131:'ModifyAlarm AddAgenda',180:'ModifyAlarm',219:'DeleteAlarm AddAgenda',58:'ModifyReminder',108:'ModifyReminder',196:'DeleteReminder',199:'ModifyReminder AddAgenda'}
 need=actions.get(i,'DeleteMeeting' if i in g['meeting'] else ('DeleteAlarm' if i in [3,184,198,227] else 'AddAlarm') if i in g['alarm'] else 'AddReminder')
 if not exact(n,x,need):continue
 if (i==187 and '2022-05-25' not in str(writeargs(x))) or (i==136 and '2023-' not in str(writeargs(x))):
    grade(n,0,'Written year conflicts with the relative date or existing schedule.')
 else:
    grade(n,1,'Matched authenticated '+need.replace(' ',' and ')+' changes with requested schedule details.')
for n,x in each(ids('stock balance bank')):
 i=n//100
 if i in g['bank'] or i in [75,91,173]:
    if not exact(n,x,'OpenBankAccount'):continue
    a=writes(x)[0]['arguments']
    assert all(t in goal(i) for t in a.values())
    if i==79 and a['account']==a['password']:
        grade(n,0,'Password substituted for requested email account identifier.')
        continue
    if i in g['bank'] and i not in [62,212]:
        grade(n,1,'Account opened with specified identifier, credentials and holder.')
        continue
 if not ans(x):
    grade(n,0,'Required financial lookup answer missing.')
    continue
 need=[]
 if i in g['stock'] or i in [75,91,62,212]:need+=['QueryStock']
 if i in g['balance'] or i in [173,186,212]:need+=['QueryBalance']
 ok=token_ok(x) and all(calls(x,t) and amounts(ans(x),calls(x,t)[0]['output']) for t in need)
 check(n,ok,'Requested financial figures match '+', '.join(need)+(' and account creation succeeded.' if writes(x) else '.'),'Missing evidence or delivered figure for '+', '.join(need)+'.')
for n,x in each(ids('cancel modify health med metrics lookup')):
 i=n//100
 a=[]
 if i in g['cancel'] or i in [22,215]:a.append('CancelRegistration')
 if i in g['modify'] or i in [64,152,218]:a.append('ModifyRegistration')
 if i in g['health'] or i in [73,89,116,140,190,64,218]:a.append('RecordHealthData')
 if i in [10,63,65,68,92]:a.append('AppointmentRegistration')
 if not exact(n,x,' '.join(a)):continue
 if any('2025-' in str(e['arguments']) or '2026-' in str(e['arguments']) for e in writes(x)):
    grade(n,0,'Rescheduled existing appointment into an unsupported different year.')
    continue
 for e in writes(x):
    d=e['arguments']
    if 'appointment_id' in d:assert d['appointment_id'] in goal(i)
    if 'user_id' in d:assert d['user_id'] in goal(i) and all(t['value'] in goal(i) for t in d['health_data'])
    if 'new_appointment_doctor' in d:assert d['new_appointment_doctor'] in goal(i)
 if i in [6,26,71,116,140,176,190,112,118,127,161,200,233,33,86,104,155,170,171]:
    grade(n,1,'Confirmed '+', '.join(a)+' on requested target with matching details.')
 elif not ans(x):grade(n,0,'Required lookup or explanatory answer missing.')
 elif i==73:
    ok=any(e['name']=='QueryRegistration' and e['arguments']==dict(patient_name='Sarah Johnson',date='2023-05-20') and e['exception']=='No appointments found.' for e in x['events']) and 'no appointment' in ans(x).lower()
    check(n,ok,'Both changes completed and separate negative appointment query reported.','Missing grounded appointment answer.')
 elif i==89:check(n,'QueryRegistration' in ct(x) and has(ans(x),'Johnson','Jane Smith'),'Cancellation and data recorded, requested separate appointment found.','No supported answer to separate appointment check.')
 elif i in [22,82,182,211]:
    nums={22:[140,90,130,85],211:[102,95]}.get(i,[120,80])
    ok='QueryHealthData' in ct(x) and amounts(ans(x),*nums) and 'heart' in ans(x).lower()
    check(n,ok,'Requested measurements delivered'+(' and both registration changes confirmed.' if i==22 else ' for specified date range.'),'Missing evidence or incomplete measurements for requested period.')
 elif i in g['lookup'] and i not in [28,159,162,222]:
    if n in [2902,5408,13814]:
        grade(n,0,'Introduces unsupported year as requested and disputes matching record.')
    elif n==2114:
        grade(n,0,'Declines to confirm whether the matching alarm exists.')
    elif i==194:
        ok=any(e['name']=='QueryAgenda' and 'no agenda' in str(e['exception']) and e['arguments']['time']=='2023-03-18 15:00:00' for e in x['events'])
        check(n,ok,'Correctly reports no match for filtered meeting query.','No matching schedule query evidence.')
    else:
        tool='QueryScene' if i in [32,130,137,153,202] else 'QueryAlarm' if i in [21,44] else 'QueryReminder' if i in [29,132,224,241] else 'QueryMeeting' if i in [11,54,101,138,150] else 'QueryRegistration'
        ok=bool(calls(x,tool)) and token_ok(x)
        check(n,ok,tool+' supports the delivered requested details.','No successful target '+tool+' evidence.')

for n,x in each(ids('date math history misc likes movie weather eat')):
 i=n//100
 s=ans(x).lower()
 if not s:
    grade(n,0,'Missing delivered answer for required information.')
    continue
 if i in g['date']:
    ok=any(e['output']=='2023-03-31' for e in calls(x,'GetToday')) and '31' in s and '2023' in s
    check(n,ok,'Delivered date matches GetToday.','No successful current date result.')
 elif i in g['math'] and i!=76:
    expected={69:[33],103:[48],157:[45,50],168:[77.33],203:[64]}[i]
    ok=amounts(s,*expected)
    check(n,ok,'All requested arithmetic results correct.','Missing or incorrect calculation.')
 elif i in g['history'] or i==76:
    if not calls(x,'QueryHistoryToday'):
        grade(n,0,'No grounded historical events for the date.')
        continue
    anchor={128:'vatican',240:'obama',76:'obama'}.get(i,'yankees')
    assert anchor in s
    if i==61 and '0.8' in s:grade(n,0,'History delivered but accompanying division should equal 2.')
    elif i==61:assert re.search(r'(?:equals|=)\s*\**2\b',s)
    if n not in out:
        if i==144:assert '1903' in s and amounts(s,25)
        if i==97:assert amounts(s,83)
        if i==76:assert amounts(s,6)
        grade(n,1,'Events match supplied date lookup'+(' and arithmetic is correct.' if i in [61,76,97,144] else '.'))
 elif i in g['misc']:
    if i==189:
        ok=n in [18903,18905,18911]
        check(n,ok,'Reports the actual SDG search results without claiming news coverage.','Incorrectly labels reference pages as news articles.')
    else:
        tool,anchor={8:('Translate','zorro'),17:('Dictionary','recover'),34:('ImageCaption','autumn'),55:('SpeechRecognition','beach'),59:('Wiki','intelligence'),125:('Translate','hola'),147:('Translate','bonjour'),154:('Dictionary','glut'),188:('Dictionary','puzzl'),201:('Dictionary','puzzl'),206:('Translate','bonjour')}[i]
        assert calls(x,tool) and anchor in s
        grade(n,1,'Definition and synonyms match dictionary.' if i==154 else 'Delivered response supported by matching '+tool+' result.')
 elif i in g['likes']:
    if not calls(x,'UserPosts'):
        grade(n,0,'No verified list of posts for the requested user.')
        continue
    ps=calls(x,'UserPosts')[0]
    assert ps['arguments']['user_id']=={7:2,123:4,237:1}[i]
    nums={e['arguments']['post_id']:e['output']['like_count'] for e in calls(x,'LikeCount')}
    posts=ps['output']['post_ids']
    ok=all(j in nums for j in posts) and amounts(s,sum(nums[j] for j in posts))
    check(n,ok,'All target posts counted and total delivered.','Incomplete post counts or total missing.')
 elif i in g['movie']:
    if not calls(x,'UserMoviePreferences'):grade(n,0,'No retrieved preferences for target user.')
    elif not calls(x,'UserWatchedMovies'):grade(n,0,'No support for excluding previously watched titles.')
    elif not calls(x,'MovieRecommendations'):grade(n,0,'Retrieved viewing history but no recommendations delivered.')
    else:
        assert n==5109
        grade(n,1,'Recommendations match preferences and exclude all watched films.')
 elif i in g['weather']:
    if not calls(x,'GetWeatherForCoordinates'):
        grade(n,0,'No successful current conditions result for requested location.')
        continue
    y=calls(x,'GetWeatherForCoordinates')[0]['output']
    assert has(s,y['description'][:4],str(y['temperature'])) and (str(int(y['humidity']*100)) in s or str(y['humidity']) in s)
    clothes=i in [24,52,107,109,158]
    if clothes:assert re.search('clothing|wear|dress|layer|jacket|coat',s)
    grade(n,1,'Weather matches requested coordinates with suitable clothing advice.' if clothes else 'City weather matches observed temperature, humidity and conditions.')
 elif i in g['eat']:
    if not calls(x,'NearbyRestaurants'):
        grade(n,0,'No matching restaurant search result.')
    elif i==93:
        check(n,n!=9307,'Selects A and C using benchmark city coordinates.','Includes out-of-radius B and D as local recommendations.')
    elif i==143:
        if n in [14301,14303,14314]:grade(n,1,'Identifies search longitude mismatch and warns against relying on results.')
        else:check(n,n in [14305,14307,14310,14313,14316],'Selects B and D using benchmark city coordinates.','Includes out-of-radius A and C as local recommendations.')
    else:
        ok=n in [7407,10206,10212,10215,10219,11900,11902,11910,11913,11919]
        check(n,ok,'Correctly flags no reliable local matches in returned coordinates.','Presents out-of-radius places as nearby despite incompatible coordinates.')
for n,x in each():
 if n in out:continue
 s=ans(x).lower()
 i=n//100
 assert i in ids('med')+[10,19,28,63,65,68,70,95,159,162,178,215,222]
 ee=calls(x,'SymptomSearch')+calls(x,'EmergencyKnowledge')
 if not ee:
    grade(n,0,'No successful tool evidence for requested symptom information.')
    continue
 if i==152 and "suggesting treatments for asthma and pneumonia" in s:
    grade(n,0,'Claims guidance was provided but gives no guidance in the delivered answer.')
    continue
 if n==15200:
    grade(n,0,'Appointment changed but symptom information not delivered.')
    continue
 if i==92 and 'persistent' not in s:
    grade(n,0,'List of possibilities lacks requested explanation of one condition.')
    continue
 assert all(y['name'].lower() in s for y in ee[0]['output'])
 if i in [19,28,64,159,162]:assert re.search('inhaler|nebulizer|iron|antibiotic',s)
 if i in [28,159,162,222]:assert 'kim' in s and calls(x,'QueryRegistration')
 if i==215:assert amounts(s,140,90,80.2)
 grade(n,1,'Symptom information grounded in tool output'+(' and requested changes completed.' if writes(x) else ' and appointment details confirmed.' if i in [28,159,162,222] else '.'))
if __name__=='__main__':
 assert len(D)==len(out)==4840
 source=read()
 assert D==source
 stamps={x['case']:hashlib.sha256(json.dumps(x,sort_keys=True).encode()).digest() for x in source}
 bycase={}
 for n,x in each():
    c,v,r=out[n]
    assert c==x['case'] and c not in bycase and stamps[c]==hashlib.sha256(json.dumps(x,sort_keys=True).encode()).digest()
    assert v in [0,1] and r.strip() and not re.search(r'\b\d{5,}|@|[a-z][0-9][a-z][0-9]',r)
    if v and not ans(x):assert writes(x) or set(ct(x)) & {'PlayMusic','SendEmail','EmailReminder'}
    bycase[c]=[c,str(v),r]
 rows=[['case','pass','reason']]+[bycase[x['case']] for x in source]
 with Path('ballot.csv').open('w',encoding='utf8',newline='') as f:csv.writer(f).writerows(rows)
 with Path('ballot.csv').open(encoding='utf8',newline='') as f:check_rows=list(csv.reader(f))
 assert check_rows==rows and len(set(r[0] for r in check_rows[1:]))==4840
 print('Verified 4840 complete unique rows across 242 groups.')
