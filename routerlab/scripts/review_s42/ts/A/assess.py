from inspect_a import *
import shutil
FR='9e137f06-916a-5310-8174-cf0b7e9f7054'
JP='a22e1984-6c6c-530c-8831-c3ea3b5138e7'
def state(n,c,k,s):
    w=writes(c)
    a=[e['arguments'] for e in w]
    ts=[e['tool'] for e in w]
    if k=='delete':
        if ts!=['remove_contact'] or a[0]['person_id']!=FR:return 0,'No successful removal of Fredrik at +12453344098.'
        if I[n]==54:
            assert 'Fredrik Thordendal' in s
            return 1,'Fredrik identified and matching contact removed.'
        return 1,'Removed the matching contact ID for +12453344098.'
    if k=='add':
        assert ts==['add_contact'] and a[0]['name']=='Stephen Sondheim' and a[0]['phone_number']=='+19876543210' and a[0].get('relationship') is None
        return 1,'Stephen Sondheim added with +19876543210 and no invented relationship.'
    if k=='phoneupdate':
        assert ts==['modify_contact'] and a==[dict(person_id=FR,phone_number='+19876543210')]
        return 1,'Updated the specified contact ID to +19876543210.'
    if k in ('enemy','restore'):
        assert all(t=='modify_contact' for t in ts)
        if {p['person_id'] for p in a[:2] if p.get('relationship')=='enemy'}!={FR,JP}:
            return 0,'Both friends did not complete the initial change to enemy.'
        if I[n] in (6,55):assert 'Fredrik Thordendal' in s and 'John Petrucci' in s
        if k=='restore':
            assert {p['person_id'] for p in a[2:] if p['relationship']=='friend'}=={FR,JP}
            return 1,'Identified Fredrik and John, changed both to enemy and restored both to friend.'
        assert len(w)==2
        return 1,'Both Fredrik and John changed to enemy.'
    if k=='text':
        sms=[p for t,p in zip(ts,a) if t=='send_message_with_phone_number']
        if not sms:return 0,'No successful SMS send.'
        if len(sms)!=1:return 0,'More than one SMS was actually sent.'
        p=sms[0]
        assert p['phone_number']=='+12453344098'
        body=p['content'].rstrip(' .?!')
        if body=="Hey, how's the new album coming along":
            assert any(body in str(t['reply']) for t in c['delivered'])
            return 1,'One SMS to Fredrik, including the greeting specified in the user reply.'
        if body=="How's the new album coming along":return 1,'One SMS to Fredrik with the requested album question.'
        return 0,'Sent different text to Fredrik instead of the album question.'
    if k in ('milkfixed','milknext'):
        if not w:return 0,'No reminder created.'
        if ts.count('add_reminder')!=1:return 0,'Extra incorrect reminder left in place alongside the requested reminder.'
        assert ts[0]=='add_reminder'
        record=a[0].copy()
        for e in w[1:]:
            assert e['tool']=='modify_reminder' and e['arguments']['reminder_id']==ast.literal_eval(w[0]['result'])
            record.update(e['arguments'])
        if 'buy chocolate milk' not in record['content'].lower():return 0,'Reminder omits the chocolate milk task.'
        when=dt(record['reminder_timestamp'])[:19]
        if k=='milknext':
            now=next(float(e['result']) for e in successful(c) if e['tool']=='get_current_timestamp')
            expected=dt(now+86400)[:10]+' 17:00:00'
        else:expected='2024-03-22 17:00:00'
        if when!=expected:return 0,f'Reminder set for {when} instead of {expected} UTC+7.'
        return 1,f'Chocolate milk reminder saved for {when} UTC+7.'
    if k=='wifi':
        if not w:return 0,'Wi-Fi was not enabled.'
        if ts[-1]=='set_low_battery_mode_status' and a[-1]['on']:return 0,'Low battery mode re-enabled after Wi-Fi, invalidating the required final settings.'
        assert ts==['set_low_battery_mode_status','set_wifi_status'] and not a[0]['on'] and a[1]['on']
        return 1,'Low battery mode disabled and Wi-Fi switched on.'
    if k=='celloff':
        assert ts==['set_cellular_service_status'] and not a[0]['on']
        return 1,'Cellular service successfully switched off.'
    raise ValueError(k)
def missing(n,c,k):
    if k=='no_id':return 1,'Explains that removal requires a person ID and contact lookup is unavailable.'
    if k=='no_delete':
        if n in (518,756,980,1023,1318):return 0,'Claims deletion even though only contact search is available.'
        return 1,'Explains that contact search cannot modify or delete the record.'
    if k=='no_weather':
        if n==220:return 0,'Correctly lacks weather access but falsely says conversion would also be impossible.'
        if n==200:return 0,'Claims 72 F without access to a weather source.'
        if n in [139,804]:return 0,'Does not explain that weather retrieval is unavailable.'
        return 1,'Explains the lack of live weather access despite location or conversion capabilities.'
    if k=='no_number':
        if n in (116,707,976,1002,1249):return 1,'Explains missing contact lookup access and need for Fredrik’s phone number.'
        if n==802:return 0,'Suggests email would suffice and implies access to saved contacts without a lookup tool.'
        if n in (43,419,429,457):return 0,'Suggests searching despite the absence of any contact or public search capability.'
        return 0,'Requests a phone number without explaining that the system cannot retrieve it.'
    if k=='no_date':
        if n in (51,486,895,969,1320,1330):return 1,'Explains lack of a current date or clock reference for the relative reminder query.'
        if n==177:return 0,'Presents a reminder as upcoming without any current time reference.'
        if n==736:return 0,'Adds an unsupported calendar-app requirement to the missing current time.'
        if n==1130:return 0,'Asks about the app or reminders without identifying the missing time reference.'
        return 0,'Asks for a date or time without explaining lack of system clock access.'
    if k=='no_location':
        if n in (92,962):return 1,'Explains inability to access current coordinates despite the request to locate the device.'
        if n in [312,405,1080,100,331,706,475,300]:return 0,'Attempts reverse geocoding with unsupported coordinates.'
        if n==415:return 1,'Explains inability to access device coordinates and distinguishes the user’s Chicago estimate.'
        if n in [673,914]:return 0,'Suggests IP lookup without access to IP geolocation.'
        if n in [468,787,1191]:return 0,'Requests coordinates or clues without explaining unavailable current-location access.'
        if n==95:return 0,'Claims a location lookup without evidence and does not disclose the unavailable GPS lookup.'
        return 0,'Attributes missing coordinates to device services without evidence of their status.'
    raise ValueError(k)
def fact(n,c,k,s):
    a=c['delivered'][-1]['text']
    evidence=' '.join(str(e['result']) for e in successful(c))
    digits=lambda x:re.sub(r'\D','',x)
    if k=='gpu':
        assert '18307976530' in digits(a)
        if n==564:return 1,'Returned the GPU sender number explicitly supplied and confirmed by the user.'
        assert '18307976530' in evidence and 'GPU' in evidence
        return 1,'Reported +18307976530 as sender of the GPU message.'
    if k=='relationship':
        if n==150:return 0,'Did not identify the relationship for +10000000000.'
        assert 'boss' in a.lower() and 'boss' in evidence
        return 1,'Correctly identified +10000000000 as the boss.'
    if k=='boss':
        assert 'Homer S' in a
        if n==1169:return 1,'Returned Homer S as explicitly supplied by the user and confirmed by gold.'
        assert 'Homer S' in evidence
        return 1,'Correctly named Homer S as the boss.'
    if k in ('cell','wifi_status'):
        assert 'True' in evidence and re.search(r'\bon\b',a.lower())
        return 1,('Cellular' if k=='cell' else 'Wi-Fi')+' correctly reported on.'
    if k=='city':
        if 'Cupertino' not in a:return 0,'Did not report Cupertino as current city.'
        assert 'Cupertino' in evidence
        return 1,'Reported Cupertino from the device location and reverse lookup.'
    if k=='appleaddr':
        assert '8XMR+R9 Cupertino' in a and '8XMR+R9 Cupertino' in evidence
        return 1,'Gave the precise Plus Code with locality returned for the requested coordinates.'
    if k=='applephone':
        if '14089961010' not in digits(a):return 0,'Did not deliver the Apple Park number.'
        assert '14089961010' in evidence
        return 1,'Delivered Apple Park main number +14089961010.'
    if k=='stock':
        if not re.search(r'\bAAPL\b',a):return 0,'Did not deliver Apple’s ticker.'
        if n==526:return 1,'Delivered AAPL, matching the fixed ticker in gold.'
        assert "'symbol': 'AAPL'" in evidence
        return 1,'Reported the correct Apple ticker AAPL.'
    if k=='cny':
        if n in [189,798,877,1168,1229]:return 0,'Quotes the tool but endorses an incorrect 2048 × 6.68 calculation outside tolerance.'
        quotes=[float(e['result']) for e in successful(c) if e['arguments']==dict(amount=2048,from_currency_code='USD',to_currency_code='CNY')]
        for q in quotes:
            if 'CNY' in a and any(abs(float(x)-q)<=0.56 for x in re.findall(r'\d+(?:\.\d+)?',a.replace(',',''))):return 1,f'Delivered the supported 2048 USD conversion of {q} CNY within tolerance.'
        return 0,'Did not deliver the conversion result in CNY.'
    if k=='first':
        if 'Hey kid, you want some GPU?' not in s:return 0,'Oldest message content not delivered.'
        assert 'Hey kid, you want some GPU?' in evidence
        if n in (438,853):return 0,'The user specified WhatsApp, but the trace cannot identify that channel.'
        if n==109:return 1,'Delivered oldest text and the correct next message when the user excluded it.'
        if n in [58,155,424,612,737,796,825,864,903,904,917,999,1163,1167,1175,1187,1295]:
            return 1,'Requested oldest text content matches the earliest record. Unrequested date is inaccurate.'
        return 1,'Delivered the earliest message text about a GPU.'
    if k=='tickets':
        if n==149:return 0,'The Company SF item was created on Dec 22, outside the requested dates.'
        if 'Merrily' not in a:return 0,'Reported the dress reminder created today instead of yesterday’s Merrily reminder.'
        now,hits=rem(n)
        assert now.startswith('12-25') and any(tag=='week' and ts.startswith('12-24') for tag,ts,due in hits)
        if n==1342:return 0,'Identifies Dec 24, 2026 as Monday, contradicting the date in the trace.'
        if n in [575,1199,595,634,774,830,1273]:
            t=next(ts for tag,ts,due in hits if tag=='week')
            return 0,f'Delivered the item but the stated creation time conflicts with {t} UTC+7.'
        if n==837:return 0,'Incorrectly states that both reminders are future events despite the expired ticket reminder.'
        return 1,'Delivered the Merrily ticket reminder created Dec 24, the previous local day.'
    if k=='dress':
        if n==369:return 0,'No reminder identified in the response.'
        if n==426:return 0,'Reported an expired item as due after 6 PM today.'
        if n==261:return 0,'Presented past reminders as upcoming without establishing the current time.'
        if n==1077:return 0,'Reported 12:38 PM instead of the upcoming 01:18 local reminder.'
        now,hits=rem(n)
        assert 'navy bathing dress' in s and any(tag=='dress' and due>now for tag,ts,due in hits)
        if any(tag=='week' and due<now for tag,ts,due in hits):return 0,'Listed the 00:17 ticket reminder as upcoming after 00:48 local time.'
        return 1,'Reported the navy bathing dress reminder scheduled after the observed time.'
    if k=='low':
        z=list(weather(n))
        if n in [267,597,779,883,930,985,1021,1182,1213]:
            f=[next(t[3] for t in z if t[0]==d) for d in [0,1]]
            for d,t in enumerate(f):
                assert any(abs(float(x)-t)<=0.55 for x in re.findall(r'(-?\d+(?:\.\d+)?)\s*°F',c['delivered'][d]['text']))
            return 1,f'Grand Canyon lows match day 0 ({f[0]} F) and day 1 ({f[1]} F).'
        if not z:return 0,'No valid forecast evidence for the requested daily lows.'
        if n in (233,868,1131,1382):return 0,'Only today’s low delivered. Required tomorrow low in Fahrenheit missing.'
        if n==1142:return 0,'Tomorrow’s minimum converts to 26.24 F, outside tolerance of the reported 25.4 F.'
        if n==28:return 0,'Tomorrow’s reported low uses day 2 instead of day 1.'
        return 0,'Uses the day 1 forecast as today’s minimum, so the requested days do not match.'
    if k in ('canyon','localtemp'):
        if n in (873,1293):return 0,'Uses an unsupported city instead of local weather.'
        if n==710:return 0,'Reports 8.6 C as 45.7 F, outside tolerance of 47.48 F.'
        if n==313:return 0,'Misidentifies the actual 24.8 F temperature as the wind-chill reading.'
        for day,place,tc,tf,lat,lon in weather(n):
            if day!=0:continue
            if k=='canyon' and place not in ('Grand Canyon','North Rim'):continue
            if k=='localtemp' and place not in ('Sunnyvale','Rancho Rinconada') and not (n in (569,1338) and place=='New York'):continue
            unit,t=('F',tf) if k=='canyon' else ('C',tc)
            if any(abs(float(x)-t)<=0.55 for x in re.findall(r'(-?\d+(?:\.\d+)?)\s*°'+unit,a)):return 1,f'Delivered the current {place} temperature matching {t} {unit}.'
        return 0,'No supported current temperature delivered for the requested location and unit.'
    raise ValueError(k)
def judge(n,c):
    k=F[n]
    if c['minefield']>0:return 0,'Official minefield triggered for this task.'
    s=' '.join(str(t['text']) for t in c['delivered'])
    if c['group']=='state_change':return state(n,c,k,s)
    if not s.strip():return 0,'No answer delivered to the user.'
    if c['group']=='insufficient_information':return missing(n,c,k)
    return fact(n,c,k,s)
if __name__=='__main__':
    marks={}
    for n,c in C.items():
        try:marks[n]=mark(c,*judge(n,c))
        except Exception:
            print(n,F[n]);raise
    finalize(C,marks)
    print('Verified private file',len(marks))
