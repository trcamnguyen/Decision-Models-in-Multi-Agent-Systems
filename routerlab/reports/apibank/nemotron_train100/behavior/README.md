# Progress Features thay đổi hành vi của LiteMAS như thế nào?

**Kết luận.** Có những ca hệ thống thật sự sửa được hành động hoặc tránh gửi câu trả lời thiếu căn cứ. Bằng chứng rõ nhất là thay đổi lúc chuyển cho chuyên gia khác và lúc gọi reviewer. Chưa thể quy trọn mức tăng 11 điểm phần trăm bao phủ API cho khả năng theo dõi tiến độ. Nhiều lần hệ thống thành công sau khi chấp nhận một bản nháp sai, dùng thêm lượt thử và nhận quan sát lỗi.

## Phạm vi và cách đọc

Đối chiếu 100 cặp trên Train-100 giữa LiteMAS gốc (`jev`) và LiteMAS thêm Progress Features (`jev_progress`). Cả hai dùng Nemotron 3.5 Decision 8B, Qwen3.5-9B và DeepSeek V4.1 Flash 1214. Không có masking trong hai cấu hình này. Đây là so sánh về cơ chế điều phối với Nemotron. Kết quả không trực tiếp đo Jev 1.14.

[Chương trình kiểm tra](../../../../scripts/analyze_apibank_progress_pairs.py) đối chiếu mã băm 200 trace với bản khóa, mã phản hồi với nhật ký và nội dung đầu ra expert/reviewer. Tôi so khớp từ đầu tới sự kiện đầu tiên có đầu ra khác nhau giữa hai bên. Ở mỗi sự kiện trước và tại điểm tách, vai trò, prompt và trạng thái phải giống nhau sau khi bỏ trường `progress`. Yêu cầu sinh văn bản còn phải có cùng mã băm đầu vào. Với router, so lựa chọn rời rạc, bỏ qua chênh lệch xác suất không được chuyển tiếp. Hai bên có cùng nhà cung cấp Nemotron tại cả 56 điểm tách bắt đầu ở router.

Bản gốc cũng đã có lịch sử hành động, bản nháp và ngân sách cục bộ. [Progress Features](../../../../src/routerlab/apibank/progress.py) làm rõ các tín hiệu như tính hợp lệ theo schema, lỗi trước đó, chuỗi bản nháp lặp, số lượt review và ngân sách toàn nhiệm vụ. Trường bổ sung chỉ chuyển cho Nemotron. Theo [workflow](../../../../src/routerlab/apibank/workflow.py), PASS cho phép đưa bản nháp sang bước định tuyến. STOP gửi bản nháp đi thực thi. ESCALATE gọi reviewer nếu còn lượt. REVISE trả phản hồi cho chính expert vừa soạn. Một hành động có tối đa 6 lượt sinh kể cả reviewer. Khi hết lượt, bản nháp được duyệt gần nhất vẫn có thể bị gửi đi.

| Nơi hai quỹ đạo bắt đầu khác | Số cặp | Progress thêm bao phủ | Progress mất bao phủ | Không đổi |
|---|---:|---:|---:|---:|
| Nemotron sàng lọc | 34 | 7 | 3 | 24 |
| Nemotron chọn expert hoặc STOP | 22 | 2 | 2 | 18 |
| Qwen sinh bản nháp | 6 | 3 | 0 | 3 |
| DeepSeek sinh nhận xét | 28 | 5 | 1 | 22 |
| Không khác đầu ra hành vi | 10 | 0 | 0 | 10 |

Trong 17 ca tăng bao phủ, 9 ca bắt đầu khác ở router. Trong 9 ca đó, 7 ca khác ngay khi xử lý bản nháp đầu tiên, trước khi có lỗi thực thi hoặc lịch sử lặp. Lúc đó thông tin như kiểm tra schema có thể hữu ích, nhưng không có căn cứ gán thành công cho phát hiện lặp. 8 trong 9 ca dùng nhiều lượt sinh hơn bản gốc, ca còn lại dùng bằng nhau. Chênh lệch 9 thắng và 5 thua ở nhóm router chỉ là phân rã mô tả theo diễn biến quan sát được, không phải ước lượng tác động nhân quả. Những thay đổi về sau còn chịu ảnh hưởng của phản hồi khác nhau từ expert và reviewer.

## Đọc diễn biến cụ thể

Chỉ số sự kiện dưới đây tính từ 0 trong mảng `events` của mỗi trace. Tệp gốc ở `runs/apibank/dev100_nemotron_v1/{jev,jev_progress}/<uid>.json` trong thư mục routerlab.

### T1-3606 · Đổi expert sửa được lỗi trước khi thực thi

Cả hai proposer đều bọc lệnh thêm chế độ ăn trong `ToolName(...)` sai cú pháp. Hai bên cùng PASS. Tại sự kiện 2, bản gốc chọn STOP, gửi lệnh sai, rồi lặp đúng lệnh đó tới khi môi trường dừng sau ba lần. Progress có `error_type=format`, chọn binder. Binder bỏ lớp bọc và tạo `add_dietary_restriction(restriction_name='low-fat')`. Công cụ trả thành công và hệ thống gửi xác nhận. Hai bên đều dùng ba lượt sinh, không có reviewer. Đây là trường hợp rõ nhất về lợi ích của chọn lại expert. Nó xảy ra trên bản nháp đầu tiên.

### T1-3756 · Điểm bằng nhau nhưng phản hồi sớm giúp tiết kiệm lượt

Người dùng muốn tìm máy chạy bộ thuê tại nhà trong 14 ngày. Cả hai tạo 4 bản nháp ToolSearcher giống nhau dù đã có get_equipment_list. Tại sự kiện 10, bản gốc PASS rồi STOP. Ba lần thực thi ToolSearcher đều lỗi trước khi reviewer giúp sửa. Progress có chuỗi lặp bằng 4 và lỗi unavailable_tool. Nemotron chọn ESCALATE. Reviewer nêu đúng API và ba đối số. Ở sự kiện 12 binder làm theo, lấy được danh sách ngay trong lần thực thi đầu. Sau đó Progress phải sửa một lệnh Finish sai định dạng. Hai bên đều trả lời, dùng 22 và 8 lượt sinh tương ứng.

### T1-5756 · Phản hồi sớm hơn sau một lỗi thật, nhưng sửa chậm

Hai bên cùng gửi ToolSearcher sai, rồi lặp bản nháp. Tại sự kiện 21, Progress ghi nhận lệnh đã thất bại, hai bản nháp giống nhau và không đổi đối số. Bản gốc PASS, Progress ESCALATE. Reviewer chỉ đúng API cần dùng. Proposer vẫn lặp, và bản đã duyệt trước đó vẫn bị thực thi khi hết lượt. Sau các lần sửa tiếp theo, Progress lấy được thông tin giấy phép, điểm 4,9 và 51 đánh giá, rồi trả lời đủ hai ý. Bản gốc hết số lần sửa mà chưa có lệnh hợp lệ. Đây là dấu hiệu phục hồi sau lỗi, dù mất 23 lượt sinh so với 18 và không thể xác định riêng trường nào đã làm Nemotron đổi quyết định.

### T1-4268 và T1-5764 · Cùng chuyển từ ESCALATE sang PASS, hai kết quả trái chiều

Ở T1-4268, bản gốc phát hiện ToolSearcher không tồn tại và reviewer đã chỉ đúng hai API. Proposer lặp y nguyên sau hai lượt sửa rồi chạm giới hạn. Progress cho qua cả sáu bản nháp sai đầu tiên, thực thi thất bại và sau đó mới gọi reviewer. Expert cuối cùng dùng get_symptoms và get_treatments, trả lời được cả hai ý. Chi phí hành vi là 17 lượt sinh thay vì 6. Tín hiệu đáng chú ý là khả năng thoát khỏi một chuỗi sửa không hiệu quả. Quyết định PASS đầu tiên vẫn cho qua một lệnh sai.

Ở T1-5764, bản gốc chuyển review ngay, expert đổi sang get_nutrition_info và trả lời sau 4 lượt sinh. Progress cũng được báo unavailable_tool nhưng chọn PASS. Proposer và binder cùng viết lại lệnh sai. Lần đầu Nemotron yêu cầu review đã hết ngân sách cục bộ. Sau hai lần thực thi lỗi, các lượt REVISE không làm expert thay đổi lệnh. Hệ thống dừng không có câu trả lời sau 18 lượt sinh.

### T1-3850 · Câu trả lời có căn cứ hơn, song không thể tách riêng tác động của Progress

Cả hai xóa buổi yoga thành công. Cả hai định trả thêm danh sách kế hoạch tập 12 tuần khi chưa gọi API lấy kế hoạch. Bản gốc PASS rồi gửi danh sách thiếu căn cứ. Progress yêu cầu review. Reviewer chỉ rõ chưa gọi get_workout_plans. Hệ thống cuối cùng truy vấn công cụ và trả tên kế hoạch theo kết quả. Khác biệt có ý nghĩa với người dùng. Tuy nhiên nhận xét ở sự kiện 2 và nội dung bản nháp Finish ở sự kiện 6 đã khác nhau trước khi router ra quyết định về Finish.

### T1-4262, T1-4121 và T3-1082 · Ba nguồn gây nhầm khi diễn giải

- T1-4262. Cùng yêu cầu reviewer kiểm tra câu trả lời thiếu lịch sử yêu cầu bảo hiểm. Một phản hồi được bọc trong mảng JSON, không đúng hợp đồng object. Bản gốc dừng với invalid_review. Bên Progress nhận object hợp lệ, tiếp tục và gọi ClaimsHistory. Điểm tách nằm ở định dạng đầu ra reviewer.
- T1-4121. Ngay sự kiện 0, Qwen của bản gốc sinh ToolName còn Qwen của Progress đã sinh check_credential hợp lệ. Chưa có quyết định nào của Nemotron. Hai yêu cầu giống nhau nhưng nhà cung cấp Qwen khác nhau.
- T3-1082. Người dùng chỉ yêu cầu tìm nhà cung cấp dịch vụ thuê xe lăn tại Los Angeles. Cả hai đều trả đúng nhà cung cấp theo kết quả công cụ. Progress gọi thêm API lấy giá, nên chỉ Progress đạt bao phủ tham chiếu. Ở đây bỏ qua API giá không làm mất thông tin được yêu cầu. Không đổi nhãn hay loại mẫu trong phân tích.

## Lặp ở lớp nào và feedback có được sử dụng không?

| Hành vi trên toàn bộ trace | Gốc | Progress |
|---|---:|---:|
| Nhiệm vụ dừng vì thực thi cùng lệnh ba lần | 14 | 5 |
| Bản nháp lặp liền kề trong cùng một hành động | 341/796 | 403/917 |
| Chuyển review khi bản nháp lặp liền kề | 63/341 | 124/403 |
| Chuyển review khi đề xuất lại một lệnh từng thực thi lỗi | 69/285 | 123/235 |
| REVISE còn lượt để expert tạo bản nháp kế | 138/160 | 162/198 |
| Trong đó bản nháp kế tiếp vẫn lặp cùng lệnh | 59/138 | 63/162 |
| Bản nháp lỗi cấu trúc được sửa hợp lệ ngay sau REVISE khi có lượt kế | 38/95 | 40/115 |

Tôi tính lại đặc trưng cho cả hai bên bằng cùng quy tắc. Lặp bản nháp xét hai lệnh kề nhau trong cùng hành động theo chữ ký chuẩn hóa. Dừng vì lặp xét chuỗi hành động gửi vào môi trường. Tín hiệu từng thất bại chỉ áp dụng khi có tên và đối số đối chiếu được. Với lỗi cú pháp không phân tích được, trường này có thể bỏ sót. Sửa hợp lệ theo schema chưa xác nhận giá trị đối số hay mục tiêu đúng. Các tỷ lệ trên có mẫu số phụ thuộc vào quỹ đạo từng cấu hình.

**Diễn giải cho khóa luận.** Có bằng chứng ở cấp hành vi rằng việc thêm thông tin trạng thái có thể đổi thời điểm chuyển reviewer và tạo cơ hội để một expert khác sửa lệnh. Chưa thấy khả năng loại bỏ lặp nội bộ hay nâng độ tin cậy của từng lượt REVISE một cách nhất quán. Chỉ số bao phủ tăng từ 46 lên 57, trong khi số lượt sinh tăng từ 967 lên 1.129. Dùng kết quả này như bằng chứng phát triển phương pháp. Khi đánh giá chính thức, đặt End Task Pass cạnh chi phí và phân biệt lỗi điều phối, lỗi sinh lệnh, lỗi định dạng phản hồi và giới hạn của chỉ số.

[100 cặp và vị trí tách](pairs.csv) · [Tổng hợp hành vi](totals.json) · [Kết quả validation](../README.md)
