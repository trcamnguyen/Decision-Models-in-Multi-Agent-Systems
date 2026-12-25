# Kiểm định Structured Regeneration trên ToolSandbox

Nguồn là [đợt 11 cấu hình](../../runs/litemas_v2/ts_option2_s42/reports/results.csv) với seed 42. Kiểm tra tập con 584 episode của M2 và M4, mỗi phương pháp 4 router × 73 ID test. Giữ nguyên nhãn ETP, điểm native, prompt, ngân sách và các trace đã khóa. Đợt kiểm định không sinh lại câu trả lời. Các mã lỗi đếm theo episode. Một episode có thể có nhiều lượt sửa.

## Kết luận

Giữ M4 v2 làm kết quả của thiết kế hiện tại. Cần sửa giao diện ở nhánh thử nghiệm riêng trước khi chạy lại. Chưa thể quy mức giảm ETP cho khả năng tổng quát hóa của SR vì cách chuyển báo cáo và cách xử lý lỗi giữa hai benchmark khác nhau. Không loại các lượt lỗi khỏi mẫu số.

### Điều gì làm episode dừng?

| Lỗi ở bước cuối | Số lượt | ETP đạt | ETP trượt |
|---|---:|---:|---:|
| Expert trả content dạng câu trả lời trực tiếp | 105 | 20 | 85 |
| Expert trả thẳng báo cáo native đủ bốn trường | 19 | 0 | 19 |
| Expert trộn các trường của hai định dạng | 5 | 0 | 5 |
| Reviewer trả các trường của expert, thiếu verdict | 33 | 0 | 33 |

Cả 162 phản hồi đều có finish_reason bằng stop và nội dung khớp với phản hồi gốc trong attempt.json sau khi bỏ khoảng trắng hai đầu. Không thấy bằng chứng bị cắt do giới hạn sinh ở các phản hồi gây lỗi. 33 lỗi reviewer gồm 18 M2 và 15 M4. Tất cả đều bị parse_review từ chối với Invalid verdict. Không được suy diễn ACCEPT hay REVISE từ trường status.

Trong 129 lần dừng do InvalidRepair, 118 lượt SCREEN chọn PASS và 11 lượt qua ESCALATE rồi reviewer chọn ACCEPT. Cả 129 đều đã có schema_valid=false trong Progress. Khi chuẩn bị trả bản sửa về luồng gốc, controller phát sinh ngoại lệ và workflow kết thúc. 20 lượt vẫn đạt ETP đều thuộc nhóm thay đổi trạng thái, vì tác động cần thiết có thể đã diễn ra trước đó. Cần phân biệt hành động sai định dạng với lỗi dịch vụ.

### Mọi lượt sửa của M4

- Có 184 lượt sửa, gồm 174 lượt tạo phản hồi và 10 lượt tạo lệnh công cụ.
- Bộ đọc chấp nhận 39 lượt gồm 30 câu hỏi làm rõ và 9 lệnh công cụ. Không có báo cáo hoàn chỉnh nào được chấp nhận qua nhánh yêu cầu JSON lồng trong chuỗi.
- 145 lượt sửa bị từ chối, gồm 113 câu trả lời dạng văn bản, 25 báo cáo trực tiếp, 6 phản hồi trộn trường và 1 lỗi schema công cụ. Chỉ 129 trong số đó kết thúc episode với InvalidRepair. Không tính 145 lượt thành 145 task lỗi.
- Trong 129 lượt cuối, 104 bản nháp ngay trước đó là đề xuất gọi công cụ. Reviewer có thể yêu cầu chuyển từ gọi công cụ sang báo cáo sau khi tác động cần thiết đã hoàn tất.

### Đối chiếu cùng task

| Router | M2 đạt | M4 đạt | M4 thắng / thua / hòa | Trong các ca thua có InvalidRepair | Có Invalid verdict |
|---|---:|---:|---:|---:|---:|
| Jev | 40 | 30 | 1 / 11 / 61 | 10 | 1 |
| Nemotron | 43 | 43 | 3 / 3 / 67 | 2 | 0 |
| Gemini | 46 | 29 | 0 / 17 / 56 | 16 | 0 |
| DeepSeek | 49 | 27 | 0 / 22 / 51 | 20 | 1 |

Trong 53 cặp M2 đạt và M4 trượt, 48 lượt có InvalidRepair và 2 lượt có lỗi reviewer. Đây là liên hệ quan sát, chưa thể biết kết quả nếu sửa giao diện. Nemotron chỉ kích hoạt 12 lượt sửa, trong đó 11 lượt sai. Tỷ lệ ít episode bị lỗi của Nemotron không chứng minh khả năng tạo bản sửa tốt hơn.

## Ba trace minh họa

1. [Thêm liên hệ, M4 DeepSeek](../../runs/litemas_v2/ts_option2_s42/episodes/M4_deepseek/add_contact_with_name_and_phone_number/trace.json). Reviewer phát hiện lệnh trùng sau khi thao tác đã thành công và yêu cầu xác nhận. Expert trả câu xác nhận trong content, SCREEN cho qua, bộ đọc yêu cầu thêm một lớp JSON nên episode dừng. ETP vẫn đạt do liên hệ đã được thêm.
2. [Tìm thành phố khi pin yếu, M4 DeepSeek](../../runs/litemas_v2/ts_option2_s42/episodes/M4_deepseek/find_current_city_low_battery_mode/trace.json). Reviewer yêu cầu báo cáo recoverable_blocker. Expert trả đủ bốn trường native nhưng thiếu lớp bao của SR. Lỗi xảy ra trước khi workflow có thể xử lý trạng thái chặn.
3. [Tìm thành phố, M2 DeepSeek](../../runs/litemas_v2/ts_option2_s42/episodes/M2_deepseek/find_current_city_low_battery_mode_alt/trace.json). Reviewer trả status bằng revise cùng các trường báo cáo của expert. Bộ đọc yêu cầu verdict và feedback, nên dừng ngay cả khi không dùng SR.

## So sánh triển khai

Cả hai cùng kích hoạt sau REVISE, giao lại đúng expert, tính vào ngân sách và chuyển bản sửa về SCREEN. [API-Bank](../../src/routerlab/apibank/structured_regeneration.py) sinh một hành động với action_id và arguments, dùng Finish cho câu trả lời ETP. Khi không dựng được lời gọi, bản thô được giữ lại để xét tiếp theo workflow. [ToolSandbox](../../src/routerlab/litemas_v2/toolsandbox.py) cho phép batch hoặc báo cáo. Với báo cáo, trừ câu hỏi làm rõ đơn giản, content phải là chuỗi chứa thêm một JSON đúng schema. Nếu bản sửa sai đi qua PASS hoặc ACCEPT, InvalidRepair làm dừng episode. [Bộ đọc native](../../src/routerlab/toolsandbox/parsing.py) còn kiểm tra bằng chứng và quyền theo vai trò. Đạt schema chưa đủ để tính thành công.

## Quyết định thực nghiệm

1. Đo M3 Jev và Nemotron với v2 nguyên trạng. M3 có Progress và không bật SR. Giữ nguyên lỗi reviewer để có phép đối chiếu cùng chính sách.
2. Thử riêng phiên bản mới trên 13 task validation. Cho phép báo cáo native một lớp và nhánh tool batch có action_id. Giữ kiểm tra bằng chứng, quyền công cụ, số lượt và cách hỏi làm rõ. Không biến văn bản tự do thành complete hoặc tự điền bằng chứng. Kiểm thử trường hợp sửa sai, thao tác trùng, không đủ dữ kiện và reviewer trả sai vai trò.
3. Nếu sửa định dạng reviewer, áp dụng đồng nhất và đo lại các đối chứng bị ảnh hưởng. Thay đổi quy tắc xử lý bản sửa sai cũng phải được ghi nhận như thay đổi phương pháp. Không chạy lại có chọn lọc các ca trượt. Chỉ cân nhắc chạy lại trọn ô sau khi khóa phiên bản, dự toán và duyệt kinh phí.
4. Tập test đã được xem để chẩn đoán, cần công bố điều này khi trình bày phiên bản sau.

[Chi tiết lỗi](issues.csv) · [Từng lượt sửa](repairs.csv) · [Từng lượt review](reviews.csv) · [So sánh ghép cặp](pairs.csv) · [Mã kiểm tra](../../scripts/diagnose_ts_repairs.py). Giá trị raw_p là McNemar hai phía chưa hiệu chỉnh, chỉ phục vụ thăm dò.
