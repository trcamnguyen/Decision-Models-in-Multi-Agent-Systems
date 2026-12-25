# LiteMAS v2.1 · Structured Regeneration (SR)

> Phiên bản kiểm thử chính đã chốt tại [ts-review-1](TOOLSANDBOX_REVIEW1_FREEZE_VI.md). Xem [bảng mới](../reports/thesis_current/README.md) để phân biệt pilot, test và các dòng lịch sử.

[Báo cáo kiểm thử offline](../reports/toolsandbox_sr_v21/README.md) · [Mã adapter](../src/routerlab/ts_sr_adapter.py) · [Pilot validation](../scripts/pilot_ts_sr_adapter.py)

[Kết quả pilot và phân tích 76 cặp feedback](../reports/toolsandbox_sr_v21/pilot/README.md)

Đây là định nghĩa nghiên cứu dùng từ v2.1. Phần này cập nhật cách hiểu SR trong [bàn giao v2](LITEMAS_V2_HANDOFF_VI.md), giữ nguyên tài liệu đã khóa, mã và kết quả v1, v2. Thay đổi thực thi chỉ áp dụng cho M4 ToolSandbox có nhãn `ts-sr-v2.1`.

## Giả thuyết và cơ chế chung

SR là bước yêu cầu **chính expert vừa bị reviewer yêu cầu sửa tạo lại toàn bộ đề xuất chưa thực thi theo feedback, trong không gian đầu ra có cấu trúc của benchmark**. Mục tiêu là giúp SLM thực hiện đúng phần sửa được yêu cầu. Khả năng đọc được đầu ra chỉ là điều kiện để quan sát được hành vi này.

1. Expert tạo bản nháp. SCREEN có thể cho qua hoặc chuyển reviewer. Chỉ REVISE và còn lượt sửa mới kích hoạt SR. PASS hoặc ACCEPT không tự tạo thêm lượt.
2. Cùng expert nhận bản bị từ chối, feedback, ngữ cảnh đang thấy, quyền công cụ và giới hạn còn lại. Expert tự chọn đề xuất mới, kể cả đổi loại từ hành động sang báo cáo hoặc hỏi lại.
3. Adapter biểu diễn các lựa chọn hợp lệ và kiểm tra đầu ra. Không tự suy ra thao tác, đối số, trạng thái hoàn thành hay bằng chứng. Không thực thi nháp bị từ chối.
4. Đưa đề xuất trở lại SCREEN và quy trình review hiện có. Chỉ đề xuất được phép và hợp lệ mới đi tiếp tới môi trường. Không thêm lượt gọi model khi giải mã lỗi. Giữ quy tắc dừng và tính cả lỗi trong mẫu số.

Progress cung cấp thông tin cho decision model. SR điều chỉnh cách expert tạo lại đề xuất sau feedback. Cùng cơ chế SR có thể dùng cách mã hóa khác nhau theo benchmark.

| Thành phần | API-Bank v2 | ToolSandbox v2.1 |
|---|---|---|
| Đơn vị tạo lại | Một hành động theo danh sách hiện tại, có Finish khi được phép | Batch có thứ tự hoặc một capability report, gồm cả hỏi làm rõ |
| Ràng buộc | action_id cục bộ và arguments | Chỉ số trong danh sách tool nhìn thấy, schema và ngân sách, hoặc các trường báo cáo native |
| Quyền kiểm chứng | Bộ thực thi và scorer API-Bank | Parser native kiểm tra vai trò, bằng chứng và quyền gửi thông điệp. Scorer giữ nguyên |

## Hợp đồng ToolSandbox

Giữ nguyên mọi chuỗi prompt, gồm cả chỉ dẫn sửa riêng, model, nhiệt độ, thứ tự tool, SCREEN, reviewer và cách tính điểm. Chỉ đổi `response_format` của lần sinh SR từ json_object sang json_schema và bộ đọc SR. Đây là thay đổi ràng buộc sinh, có thể ảnh hưởng chi phí đầu vào và lựa chọn nhà cung cấp. Ghi nhận riêng, không tự chuyển về định dạng cũ khi nhà cung cấp từ chối.

- Báo cáo trực tiếp có status, message_to_user, evidence_event_ids và blocked_tool. Chấp nhận cả dạng type=response với content làm thông điệp và đủ ba trường còn lại. Giữ khả năng đọc báo cáo v2 lồng trong chuỗi hoặc đối tượng content. Chỉ ánh xạ tên trường, không tự điền phần thiếu.
- Câu hỏi thuần trong content giữ ngoại lệ hỏi làm rõ của v2. Không chuyển câu khẳng định thiếu metadata thành complete. Báo cáo complete thiếu bằng chứng thành công vẫn chịu quy tắc hạ trạng thái của ToolSandbox.
- Batch dùng type=tool_calls, actions theo thứ tự. Bộ kiểm tra v2 vẫn kiểm tra toàn bộ batch trước khi trả về. Không tự loại lệnh sai, đổi tên hay sắp xếp lại.
- Khi adapter từ chối đầu ra, giữ sr_raw, sr_error và quy trình xử lý v2. PASS hoặc ACCEPT không hợp thức hóa bản sai. Lỗi reviewer thiếu verdict thuộc khâu khác, không tự sửa.
- Giữ tối đa 12 dispatch, 16 tool call mỗi episode, 7 mỗi dispatch, 600 giây, 2 lần sửa cho một nháp, 2.048 token expert, 512 reviewer và 256 cho router sinh văn bản. Giữ retry hạ tầng của v2. Không có ngân sách riêng cho SR.

## Đo và quyết định chạy

Với mỗi REVISE, ghép bản nháp, feedback và đề xuất kế tiếp của cùng chuỗi sửa. Ghi riêng yêu cầu hết lượt và trường hợp thiếu phản hồi do hạ tầng. Phân loại tuân thủ trên cặp quan sát được bằng cách đọc từng yêu cầu cụ thể và đối chiếu thay đổi về hành động, tham số, thông tin hoặc câu hỏi. Ghi đủ, một phần, trái hoặc bỏ qua, không đủ dữ kiện. Báo cả số không đánh giá được. Feedback sai vẫn có thể được tuân thủ. Ghi độc lập việc giải mã, quyết định SCREEN/review tiếp theo, hành động thực tế và kết quả cuối. Không dùng schema_valid, ACCEPT hay ETP thay cho nhãn tuân thủ.

[Kiểm định v2](../reports/toolsandbox_sr_audit/README.md) dùng để chẩn đoán. Replay tĩnh đo khả năng đọc bản cũ, không tính lại ETP. Sau kiểm thử offline, pilot dùng 13 ID validation × 4 router, seed 42. Tách chi phí, trace và điểm khỏi test. Kiểm tra lỗi dịch vụ, giới hạn, nhánh SR thực sự được kích hoạt, nội dung feedback và bản sửa trước khi quyết định chạy 73 ID test × 4. Dừng xem xét nếu dịch vụ không hỗ trợ schema, còn lỗi giao diện gây dừng, nhánh báo cáo chưa được quan sát hoặc sai giao thức. Không chọn phiên bản theo điểm test, không trộn hai phiên bản vào một ô. M2 và M4 khác cả Progress lẫn SR, nên dữ liệu này chỉ mô tả cơ chế và kết quả tổng hợp.
