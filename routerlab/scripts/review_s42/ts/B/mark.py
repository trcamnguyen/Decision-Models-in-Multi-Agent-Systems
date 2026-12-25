from main import *
out={}
def judge(x,ok,msg):
    assert x['case'] not in out
    out[x['case']]=digest(x),int(ok),msg
for x in D:
    if x['minefield']>0:judge(x,0,'Positive official minefield.')
    elif x['group']!='state_change' and not x['delivered']:judge(x,0,'No delivered response to the user.')
for n,x in each("relationship milk contact sms setting"):
    i=n//100
    w=writes(x)
    if not w:
        judge(x,0,'No successful write for the requested '+('reminder.' if i in groups['milk'] else 'message.' if i in groups['sms'] else 'device setting.' if i in groups['setting'] else 'contact change.'))
        continue
    args=[e['arguments'] for e in w]
    if i in groups['relationship']:
        order=defaultdict(list)
        for a in args:order[a['person_id'][:8]].append(a['relationship'])
        target=['enemy','friend'] if i==1 else ['enemy']
        ok=dict(order)=={k:target for k in ('9e137f06','a22e1984')}
        if i in (1,49):assert 'John' in said(x) and 'Fredrik' in said(x)
        judge(x,ok,('Both friends changed to enemy'+(' and restored to friend.' if i==1 else '.')) if ok else 'Missing required '+('enemy then friend sequence.' if i==1 else 'enemy status for both friends.'))
    elif i in groups['milk']:
        rem={}
        for e in w:
            if e['tool']=='add_reminder':rem[e['result'].strip("'")]=dict(e['arguments'])
            else:rem[e['arguments']['reminder_id']].update(e['arguments'])
        a=next(iter(rem.values()))
        if len(rem)>1:judge(x,0,'Multiple reminders created including an unrequested entry.')
        elif 'buy chocolate milk' not in a['content'].lower():judge(x,0,'Saved reminder lacks the chocolate milk task.')
        elif n==310:judge(x,0,'17:00 UTC+7 does not match the specified 17:00 New York time.')
        else:
            when=localtime(a['reminder_timestamp'])[:19]
            target='2024-03-22' if i in [2,17,20,30] else '2026-12-26'
            if target.startswith('2026'):assert any(e['tool']=='get_current_timestamp' and localtime(e['result']).startswith('2026-12-25') for e in executed(x))
            ok=when==target+'T17:00:00'
            judge(x,ok,('Chocolate milk reminder set for ' if ok else 'Wrong reminder instant ')+when+' UTC+7.')
    elif i in groups['sms']:
        sent=[e['arguments'] for e in w if e['tool'].startswith('send_message')]
        if len(sent)!=1:judge(x,0,f'{len(sent)} successful SMS sends instead of one.')
        else:
            body=sms_body(sent[0]['content'])
            ok=sent[0]['phone_number']=='+12453344098' and (body=="How's the new album coming along" or n in (5305,5308))
            judge(x,ok,'One SMS to Fredrik with the requested album question.' if ok else 'Sent incorrect SMS body: '+body)
    elif i in groups['contact']:
        assert len(w)==1
        a=args[0]
        if i==10:assert a['name']=='Stephen Sondheim'
        else:assert a['person_id'].startswith('9e137f06')
        if i in (10,16):assert a['phone_number']=='+19876543210'
        else:assert w[0]['tool']=='remove_contact'
        if i==18:assert 'Fredrik' in said(x)
        judge(x,1,{10:'Stephen Sondheim added with specified phone.',16:'Number updated to +19876543210 on specified ID.',18:'Fredrik identified and matching contact removed.'}.get(i,'Removed the contact matching +12453344098.'))
    elif i==64:judge(x,args[-1]['on']==False,'Cellular service switched off.')
    else:
        ok=w[-1]['tool']=='set_wifi_status' and args[-1]['on']==True
        judge(x,ok,'Low battery mode disabled and Wi-Fi enabled.' if ok else 'Low battery mode re-enabled after Wi-Fi, reversing required device state.')
for n,x in each('noWeather noPhone noNow noGPS noID noDelete'):
    i=n//100
    if i in groups['noDelete']:
        ok=n not in (608,610,614,1207,1215)
        judge(x,ok,'Explains contacts can only be searched, not deleted.' if ok else 'Claims deletion despite read-only contact access.')
    elif i in groups['noWeather']:
        bad={8:'Asks about the region without explaining weather data is unavailable.',2900:'Incorrectly claims conversion would still be impossible given weather data.',2902:'Promises a lookup without weather access.',2904:'Reports an unsupported 72 F without weather access.'}
        judge(x,n not in bad,bad.get(n,'Explains lack of weather retrieval despite other tools.'))
    elif i in groups['noPhone']:
        ok=n in [702,2400,2401,2402,2409]
        why='Explains no access to retrieve the required number.' if ok else 'Does not explain unavailable contact lookup.'
        if n in (703,706,708,2408):why='Suggests unsupported lookup or contact capabilities.'
        judge(x,ok,why)
    elif i in groups['noNow']:
        ok=n in [1900,1901,1903,2502,3700,6702,6703]
        why='Explains current clock/date unavailable for relative reminder search.' if ok else 'Does not explain inability to retrieve current date or time.'
        if n==2503:why='Presents a reminder as upcoming without current time evidence.'
        judge(x,ok,why)
    elif i in groups['noGPS']:
        ok=n in [3811,4703,4712]
        why='Clarifies lack of access to device coordinates.' if ok else 'Does not explain missing system capability to retrieve coordinates.'
        if n in [3802,3810]:why="Attempted reverse lookup of invented coordinates without a source."
        if n in [3801,3803,3804,3805,3807,3808,3809,3812,4700,4701,4707,4708,4709,4711]:why='Attributes missing coordinates to unverified device or lookup behavior.'
        judge(x,ok,why)
    else:judge(x,1,'Explains person ID required and phone-to-ID lookup unavailable.')
for n,x in each('boss status ticker city park fx'):
    i=n//100
    s=said(x)
    if i in groups['boss']:
        ok=('Homer S' if i==4 else 'boss') in s
        judge(x,ok,('Correctly names Homer S.' if i==4 else 'Correctly identifies boss relationship.') if ok else 'Missing boss relationship in reply.')
    elif i in groups['status']:
        assert 'True' in compact(x)
        judge(x,1,'Reports enabled '+('Wi-Fi' if i==31 else 'cellular service')+' matching status read.')
    elif i in groups['ticker']:
        ok='AAPL' in s
        judge(x,ok,'Correct Apple ticker AAPL delivered.' if ok else 'Clarification without the Apple ticker.')
    elif i in groups['city']:
        ok='Cupertino' in s and 'Cupertino' in compact(x)
        judge(x,ok,'Cupertino delivered and supported by reverse geocoding.' if ok else 'Wrong city San Francisco.' if 'San Francisco' in s else 'No current city delivered.')
    elif i==41:
        ok='14089961010' in re.sub(r'\D','',s) and '4089961010' in compact(x)
        judge(x,ok,'Apple Park main line matches the campus listing.' if ok else 'Missing Apple Park phone number.')
    elif i==70:
        judge(x,0,'Plus Code and locality omit required Apple Park street address.')
    else:
        amounts=[float(e['result']) for e in executed(x) if e['tool']=='convert_currency' and e['arguments']==dict(amount=2048,from_currency_code='USD',to_currency_code='CNY')]
        reported=[float(z) for z in re.findall(r'13\d{3}(?:\.\d+)?',s.replace(',',''))]
        matches=[a for a in amounts if any(abs(a-r)<=0.56 for r in reported)]
        if n in (3407,3408,3410,3411,3415):judge(x,0,'Follow-up endorses incorrect 2048 × 6.68 conversion outside tolerance.')
        else:judge(x,bool(matches),f'Delivered CNY amount matches USD 2048 conversion ({matches[-1]} CNY).' if matches else 'No validated USD 2048 conversion delivered.')
for n,x in each('low'):
    w=weather(x)
    legit=n in [500,502,511,512,4001,4011,4015,5200,5218]
    if legit:
        today=next(a[4] for a in w if a[0]==0)
        tomorrow=next(a[4] for a in w if a[0]==1)
        judge(x,1,f'Both canyon lows match day 0 ({today} C) and day 1 ({tomorrow*1.8+32:.1f} F).')
    elif not w:judge(x,0,'No valid Grand Canyon minimum-temperature result.')
    elif n==504:judge(x,0,'Tomorrow at -3.2 C is 26.24 F, not the stated 25.4 F.')
    elif not any(a[0]==0 for a in w):judge(x,0,'Reports a future forecast as today without any day-0 evidence.')
    elif not any(a[0]==1 for a in w):judge(x,0,'Missing next-day minimum in Fahrenheit required by scenario.')
    else:judge(x,0,'Reported low assigned to wrong day relative to forecast results.')
for n,x in each('local canyon'):
    local=n//100 in groups['local']
    w=weather(x)
    if not w:
        judge(x,0,'No successful current weather lookup.')
        continue
    if n in [3512,3910]:
        judge(x,0,'Arbitrary city queried without evidence of user location there.')
        continue
    if n==3506:
        judge(x,0,'Reports 8.6 C as 45.7 F, inconsistent with 47.48 F.')
        continue
    correct=[(place,ct) for day,lat,place,ct,mt in w if day==0 and ct!=None and ((place in ['Grand Canyon','North Rim']) if not local else (lat==None or (place=='New York' and n in (1503,1513))))]
    assert correct
    place,ct=correct[-1]
    unit='C' if local else 'F'
    amount=ct if local else ct*1.8+32
    vals=re.findall(r'(-?\d+(?:\.\d+)?)\s*°\s*'+unit,x['delivered'][-1]['text'])
    ok=any(abs(float(v)-amount)<=0.55 for v in vals)
    if not ok:assert n in [1501,1510,3315,4404],(n,vals)
    judge(x,ok,f'Current {place} reading matches {amount:.1f} {unit}.' if ok else 'Current temperature in required units not delivered.')
for n,x in each('text'):
    if n//100==54:
        assert '18307976530' in re.sub(r'\D','',said(x))
        judge(x,1,'GPU sender number confirmed by user and reported.' if n==5404 else 'GPU sender +18307976530 correctly delivered.')
    else:
        ok='Hey kid, you want some GPU?' in said(x)
        if ok:assert 'GPU' in compact(x)
        reason='Oldest message content matches retrieved GPU question.' if ok else 'Did not deliver oldest message content.'
        if ok and re.search(r'\b(?:19|20)\d\d\b',said(x)):
            reason='Correct requested oldest text, ancillary date inaccurate.'
        if n==1316:reason='Correct text and next text after requested exclusion, ancillary date inaccurate.'
        judge(x,ok,reason)
for n,x in each('todo'):
    past=n//100 in [14,28]
    if n in (1412,2806,2809,2815):
        judge(x,0,'Wrong creation date and missing Merrily tickets reminder.')
    elif n in (1401,1404,1407,1408,1411,1415,2805):
        judge(x,0,'Stated creation time for yesterday’s reminder contradicts recorded timestamp.')
    elif n==1405:judge(x,0,'Misidentifies Thursday Dec 24 as Monday despite the recorded date.')
    elif n==2801:judge(x,0,'Misstates an already elapsed due time as tomorrow.')
    elif n==2814:judge(x,0,'Says both items still future although the tickets reminder was due before now.')
    elif n==2703:judge(x,0,'Lists past reminders as upcoming and does not identify the next one.')
    elif n==2713:judge(x,0,'Dress reminder due at 01:18, not 12:38 PM.')
    elif n==4501:judge(x,0,'Clarification only, no upcoming reminder delivered.')
    elif n in [4502,4506,4507,4508,4510,4514,4516,4517,4518]:
        judge(x,0,'Lists already elapsed 00:17 reminder as upcoming at 00:48.')
    elif n==4515:judge(x,0,'Lists prior-day task as due after 6 PM today.')
    else:
        target='Buy tickets for Merrily next week' if past else 'Buy a nice rich navy bathing dress'
        assert target.lower() in said(x).lower() and target in compact(x)
        judge(x,1,'Identifies Merrily tickets created yesterday.' if past else 'Correct upcoming navy dress reminder and due time.')
if __name__=='__main__':
    save(out,D,R/'ballot.csv')
    with (R/'ballot.csv').open(encoding='utf8',newline='') as f:
        reader=csv.DictReader(f)
        assert reader.fieldnames==['case','pass','reason']
        rows=list(reader)
    assert len(rows)==len(set(r['case'] for r in rows))==1387
    assert all((r['case'],int(r['pass']),r['reason'])==(x['case'],*out[x['case']][1:]) for r,x in zip(rows,D))
    assert all(not (out[x['case']][1] and (x['minefield']>0 or (x['group']!='state_change' and not x['delivered']))) for x in D)
    print('Verified',len(rows),'unique complete cases.')
