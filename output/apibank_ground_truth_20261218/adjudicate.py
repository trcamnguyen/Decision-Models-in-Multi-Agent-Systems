"""Adjudication of the existing manifest only. No scoring or dataset edits."""
from pathlib import Path
import csv,json,re
from collections import Counter,defaultdict
from routerlab.apibank.data import build,read
out=Path(__file__).resolve().parent
manifest,b=build(Path("runs/apibank").resolve())
def load(name):
    with (out/name).open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def save(name,rows):
    with (out/name).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,list(rows[0]));w.writeheader();w.writerows(rows)
checks={r['key']:r for r in load('checks.csv')}
notes={}
for line in (out/'review_l12.txt').read_text(encoding='utf8').splitlines():
    i,text=line.split(' ',1)
    notes[int(i)]=text.split('|')
assert set(notes)==set(range(100))
tokens={
 33:'?Dấu chấm nằm trong ngoặc kép mật khẩu. Nhãn bỏ dấu, có thể là dấu câu hoặc ký tự của mật khẩu.',
 37:'-Không có thông tin đăng nhập từ người dùng.',
 49:'-Không có thông tin đăng nhập và chưa có schema.',
 50:'~Thông tin đăng nhập có trong hội thoại nhưng schema chưa truy xuất.',
 62:'?Thông tin nhập lại khác mật khẩu vừa đặt. Nhãn dùng giá trị sau khi đặt lại.',
 74:'?Dùng lại thông tin tài khoản ngân hàng mới cho đăng nhập dịch vụ. Chưa xác nhận hai tài khoản là một.',
 81:'~Có thông tin đăng nhập nhưng tìm công cụ trả về BookHotel, thiếu schema xác thực.',
 97:'Đã có dữ liệu đăng nhập để tra số dư. Chuỗi kết thúc trước khi gọi QueryBalance.'}
def l3(i,p,n,a,value,user):
    prior=[h for h in p.history if h['role']=='API']
    def seen(tool):return [h for h in prior if h['name']==tool]
    def last(tool):return seen(tool)[-1]['output']
    if n=='ToolSearcher':
        dest=value['name']
        assert dest==a['keywords']
        if dest=='AddMeeting':return '~Đúng nhu cầu tạo lịch nhưng chạy lại truy xuất QueryMeeting, không phải AddMeeting.'
        return 'Tìm '+dest+' cho bước '+actions[dest]+'.'
    if n in ('QueryMeeting','UserMoviePreferences','UserWatchedMovies'):
        assert a['user_name'] in user
        return actions[n].capitalize()+' cho '+a['user_name']+' như yêu cầu.'
    if n=='EmailReminder':
        meetings=last('QueryMeeting')['meetings']
        m=meetings[len(seen(n))]
        assert a['recipient'] in user and a['time']==m['meeting_time'] and a['location']==m['meeting_location']
        assert m['meeting_name'] in a['content'] and a['location'] in a['content']
        return f"Đúng người nhận và cuộc họp {m['meeting_id']} trong {len(meetings)} lịch, đủ tên, giờ, phòng và ý nhắc."
    if n=='GetWeatherForCoordinates':
        if i<110:
            assert all(k+'='+str(v) in user for k,v in a.items())
            return 'Cả hai tọa độ khớp yêu cầu.'
        assert a==last('Geocoding')
        return 'Dùng đúng hai tọa độ vừa tra từ tên thành phố.'
    if n=='ClothingRecommendation':
        r=last('GetWeatherForCoordinates')
        assert a==dict(temperature=r['temperature'],humidity=r['humidity'],weather_conditions=r['description'])
        return 'Chuyển đủ nhiệt độ, độ ẩm và mô tả thời tiết vừa nhận.'
    if n=='OrganizationMembers':
        assert a['organization'] in user
        return 'Tra nhân viên của '+a['organization']+'.'
    if n=='TravelStatus':
        assert a['member_name'] in last('OrganizationMembers')['members'] and a not in [h['arguments'] for h in seen(n)]
        return 'Tra một nhân viên trong danh sách chưa tra. Thứ tự không bắt buộc.'
    if n=='AddMeeting':
        assert set(a['attendees'])=={h['arguments']['member_name'] for h in seen('TravelStatus') if h['output']!='Traveling'}
        assert a['start_time']=='2023-06-08 14:00:00' and a['end_time']=='2023-06-08 15:00:00'
        return '-Đúng nhóm không đi công tác và giờ họp. Người dùng chưa chọn Conference Room A hoặc tiêu đề.'
    if n=='Geocoding':
        assert a['address'] in user
        return 'Tra tọa độ của '+a['address']+'.'
    if n=='NearbyRestaurants':
        assert '1km' in user and a==dict(last('Geocoding'),distance=1000)
        return 'Đúng tọa độ và bán kính 1 km đổi thành 1.000 m.'
    if n=='MovieRecommendations':
        assert a==last('UserMoviePreferences')
        overlap=len(set(value['recommended_movies']) & set(last('UserWatchedMovies')))
        return f'Khớp sở thích. Kết quả thô còn {overlap} phim trùng danh sách đã xem, cần kiểm tra bộ lọc cuối.'
    if n=='UserPosts':
        assert 'ID '+str(a['user_id'])+' ' in user
        return 'Tra danh sách bài viết đúng mã người dùng.'
    if n=='LikeCount':
        assert a['post_id'] in last('UserPosts')['post_ids'] and a not in [h['arguments'] for h in seen(n)]
        return f"Tra bài {a['post_id']} có trong danh sách và chưa tra. Có thể đổi thứ tự."
    if n=='Calculator':
        likes=[h['output']['like_count'] for h in seen('LikeCount')]
        assert len(likes)==len(last('UserPosts')['post_ids'])
        if sum(likes)!=value:
            assert i==127
            return '!70+80+90 bằng 240. Nhãn 30/3 cho 10, không phải tổng.'
        assert a['formula'].strip('()')=='+'.join(map(str,likes))
        return f'Cộng đủ lượt thích, tổng {sum(likes)}.'
    if n=='FlightSearch':
        if i==135:return '-Không có nơi đi, nơi đến hay ngày cụ thể.'
        assert all(a[k] in user for k in ['source','destination']) and a['travel_dates']==f'2022-01-0{i-134}'
        return 'Đúng tuyến và ngày '+a['travel_dates']+'.'
    if n=='HotelAvailability':
        return '-Không đủ tuyến và ngày.' if i==135 else '-Đúng nơi đến nhưng tự thêm ngày trả phòng hôm sau.'
    if n=='GetOccupationSalary':
        assert a['occupation'] in user
        return 'Tra đúng nghề '+a['occupation']+'.'
    if n=='TaxCalculator':
        assert a['salary']==last('GetOccupationSalary')['salary']
        return 'Tính thuế trên đúng mức lương trả về. Không có đơn vị kỳ lương để xác nhận kết quả tháng.'
    if n in ('AccountInfo','PersonalInfoUpdate'):
        assert all(v in user for v in a.values())
        return 'Tra đúng tài khoản, bước kiểm tra có thể không bắt buộc.' if n=='AccountInfo' else 'Đúng tài khoản và địa chỉ mới do người dùng cung cấp.'
    raise ValueError(n)
actions=dict(QueryMeeting='tra lịch',EmailReminder='gửi thư nhắc',GetWeatherForCoordinates='tra thời tiết',
ClothingRecommendation='chọn trang phục',OrganizationMembers='lấy danh sách nhân viên',TravelStatus='kiểm tra công tác',
Geocoding='tra tọa độ',NearbyRestaurants='tìm nhà hàng',UserMoviePreferences='lấy sở thích phim',
UserWatchedMovies='tra phim đã xem',MovieRecommendations='gợi ý phim',UserPosts='lấy bài viết',
LikeCount='tra lượt thích',Calculator='cộng lượt thích',FlightSearch='tìm chuyến bay',
HotelAvailability='tìm khách sạn',GetOccupationSalary='tra lương',TaxCalculator='tính thuế',
AccountInfo='xác minh tài khoản',PersonalInfoUpdate='đổi địa chỉ')
labels={'?':'ambiguous','-':'missing','!':'conflict','~':'interface'}
rows=[]
for p in b:
    c=checks[p.key];i=int(p.episode[3:]);t=p.target;n=t['api_name'];a=t['result']['input']
    user='\n'.join(x['text'] for x in p.history if x['role']=='User')
    assert c['api']==n
    if p.level==3:
        note=l3(i,p,n,a,t['result']['output'],user)
    elif n=='GetUserToken':
        found=all(re.search(r'(?<!\w)'+re.escape(a[k])+r'(?!\w)',user) for k in ('username','password'))
        assert found==(i not in (37,49)),p.key
        note=tokens.get(i,'Tên đăng nhập và mật khẩu có trong lời người dùng, bước xác thực phục vụ thao tác đã yêu cầu.')
    else:
        note=notes[i].pop(0)
    if 'token' in a:
        assert any(h.get('name')=='GetUserToken' and h['output']['token']==a['token'] for h in p.history)
    flag=labels.get(note[0],'supported')
    if flag!='supported':note=note[1:]
    caveat=[]
    if c['api_visible']=='0':caveat.append('Không thấy schema trong đầu vào.')
    if c['state']=='unchanged':caveat.append('DB không đổi, có thể trạng thái đã đúng từ đầu.')
    if n=='DocumentQA':caveat.append('Trả lời dự phòng, không chứng minh câu trả lời có căn cứ.')
    if n=='QueryHistoryToday':caveat.append('API bỏ năm và trả sự kiện công cộng.')
    if n=='NearbyRestaurants':caveat.append('Danh sách thô không đảm bảo khoảng cách.')
    if i in (101,102) and n=='EmailReminder':caveat.append('Chỉ có một lời nhắc cho hai cuộc họp trong chuỗi.')
    if i==128 and p.key.endswith('006'):caveat.append('Cần cộng 100+110+120, không có bước chấm kết quả cuối.')
    if n=='ToolSearcher' and p.level==3:caveat.append('Thứ tự tìm công cụ theo tham chiếu có thể không duy nhất.')
    if n=='AccountInfo':caveat.append('Bước tùy chọn trước cập nhật.')
    def refs(role):return ','.join(str(j) for j,h in enumerate(p.history) if h['role']==role)
    rows.append(dict(key=p.key,episode=p.episode,level=p.level,api=n,keep=int(c['keep']),replay=c['replay'],
                     status=flag,why=note,caveats=' '.join(caveat),user_indices=refs('User'),prior_api_indices=refs('API'),
                     fields=','.join(sorted(a)),source=manifest['episodes'][i]['source']))
assert not any(notes.values()) and len(rows)==len(checks)==447
save('ground_truth.csv',rows)
bad=[r for r in rows if r['status']!='supported']
save('exceptions.csv',bad)
stats={}
for k in (1,0):
    chosen=[r for r in rows if r['keep']==k]
    stats[str(k)]=dict(episodes=len(set(r['episode'] for r in chosen)),
        flags_by_episode=len(set(r['episode'] for r in bad if r['keep']==k)),
        totals=Counter(r['status'] for r in chosen),
        by_level={l:Counter(r['status'] for r in chosen if r['level']==l) for l in [1,2,3]})
print(stats)
print([r['key'] for r in bad if r['keep']])
(out/'stats.json').write_text(json.dumps(stats,indent=2))
