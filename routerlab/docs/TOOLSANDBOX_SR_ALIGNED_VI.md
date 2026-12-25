# ToolSandbox M4 · Đồng bộ chỉ dẫn SR với schema phẳng

Phiên bản thử nghiệm `ts-sr-flat-turn-v2`, seed 42. [Pilot trước](../reports/toolsandbox_sr_v21/combined/README.md) giữ nguyên. Phạm vi là 13 task validation với bốn router. Không thay đổi định nghĩa [Structured Regeneration](LITEMAS_V2_1_SR_VI.md) hoặc cách chấm ETP.

## Quyết định thiết kế

Giữ schema. Trong phiên bản ToolSandbox cài đặt tại máy chạy, `tool_sandbox/roles/openai_api_agent.py` (dòng 96–122) chuyển nội dung tới USER hoặc gửi lệnh tới EXECUTION_ENVIRONMENT. Vòng hội thoại ở `tool_sandbox/common/scenario.py` kiểm tra conversation_active. ToolSandbox không buộc expert phải đưa ra một báo cáo JSON bốn trường. Các trường đó thuộc [giao tiếp nội bộ RouterLab](../src/routerlab/toolsandbox/operations.py) và [parser](../src/routerlab/toolsandbox/parsing.py).

- Báo cáo dùng status, message_to_user, evidence_event_ids, blocked_tool. Status điều khiển tiến độ, câu hỏi, hoàn thành hoặc trở ngại. Hai trường cuối hỗ trợ kiểm chứng bằng chứng và phân biệt thiếu công cụ với lỗi có thể khắc phục. Khi gửi cho user, chỉ phát nội dung message_to_user được workflow cho phép.
- Batch dùng type=tool_calls và actions. Mỗi action tham chiếu chỉ số tool cục bộ và arguments theo schema. Adapter ánh xạ sang lời gọi native trước khi thực thi. Khi không còn tool hay ngân sách, chỉ cho phép báo cáo.
- SR có thể đổi loại đề xuất sau feedback. Không dùng quy tắc phân loại từ khóa reviewer, không ghim tool, không tự điền bằng chứng và không thêm lượt sinh.

## Thay đổi riêng của phiên bản này

[Adapter](../src/routerlab/ts_sr_aligned.py) thay chỉ dẫn riêng trên request tái tạo sau REVISE. Bảo toàn lời nhắc hệ thống của expert, tin nhắn trước đó, đề xuất bị bác, feedback, danh sách tool có thứ tự và ngân sách. Nhánh báo cáo yêu cầu đúng bốn trường trực tiếp, kể cả needs_input. Không còn hướng dẫn bọc type=response hay nhét câu hỏi vào content. Nhánh tool chỉ được mô tả khi thực sự có thể gọi. Decoder từ chối các dạng cũ ngoài schema, sau đó sử dụng cùng kiểm tra kiểu, bằng chứng, quyền và giới hạn của workflow. Ghi riêng sr_schema_match và sr_error. Dữ liệu cũ tiếp tục dùng decoder tương ứng với phiên bản gốc.

SCREEN và reviewer kiểm tra đề xuất sau giải mã, tiếp tục dùng prompt và miền lựa chọn cũ. Không sửa simulator, quy tắc chuyển lượt, vai trò, router, Progress, scorer, API-Bank hoặc giới hạn v1/v2. Nhật ký bổ sung chỉ được đọc sau khi chạy. Dùng một tiến trình riêng cho từng worker. Thay thế hàm trong phạm vi chạy được khôi phục khi thành công hay phát sinh ngoại lệ.

## Kiểm chứng trước pilot

[Kiểm thử đơn vị](../tests/test_ts_aligned.py) bao phủ năm trạng thái, định dạng sai, thiếu quyền, giữ nguyên nội dung feedback qua hai lần sửa, thứ tự batch, giới hạn và khôi phục hàm cũ. [Kiểm tra tích hợp](../scripts/check_ts_aligned.py) chặn kết nối ngoài và dùng môi trường ToolSandbox thật với phản hồi mô phỏng.

1. Trên bốn router, kiểm tra ba hướng khi tool còn khả dụng. Lệnh lặp chuyển sang câu trả lời có bằng chứng, báo cáo chưa có căn cứ chuyển sang tra cứu, lệnh bị bác chuyển sang hỏi người dùng. Kiểm tra số lần thực thi thực tế lần lượt là 1, 1 và 0. Kiểm tra cả thông điệp tới simulator, trạng thái dừng và request thực gửi.
2. Kiểm tra hai nhánh kết thúc và tiếp tục trên bốn bản ghi pilot đầu tiên của tình huống nhiều lượt (25–28). Riêng 26 DeepSeek dùng trường báo cáo đã giải mã của chính bản ghi để thay vỏ cũ trong bộ nhớ. Không sửa dữ liệu trên đĩa. Phần tiếp diễn dùng phản hồi dựng sẵn. Đây là kiểm tra giao tiếp, không phải phát lại giống từng byte.
3. Chạy đủ 52 cặp task và router với REVISE có kiểm soát ở outcome_verifier không có tool. Kiểm tra không rò task_id, mỗi yêu cầu có phản hồi, đúng schema và cùng ngân sách. [Kết quả offline](../reports/toolsandbox_sr_v21/aligned/offline.json) không được tính ETP.

Từ routerlab, dùng Python trong môi trường native ToolSandbox, thêm src và scripts vào PYTHONPATH. Lệnh đầu kiểm thử tích hợp. Lệnh sau mặc định chỉ kiểm tra kế hoạch và không gọi API.

```text
python -B scripts/check_ts_aligned.py
python -B scripts/validate_ts_aligned.py
```

[Chương trình validation](../scripts/validate_ts_aligned.py) kiểm tra mã băm adapter và các ca offline, sử dụng thư mục mới `runs/litemas_v2_1/ts_aligned_validation_s42`. Chỉ chạy trả phí khi có trần mới được duyệt. Không tự động chạy test.

## Tiêu chí đọc pilot tiếp theo

Cần quan sát model thật có chuyển từ gọi tool sang báo cáo hoặc hỏi khi còn tool hay không. Đếm riêng từng loại đầu ra theo quyền dùng tool, tuân thủ schema, tuân thủ nội dung feedback, REVISE hết lượt, hành động thực thi, lời đến user và ETP theo cặp. Nếu chỉ sinh batch dù cần trả lời, phải xem lại log trước khi chạy test. Không suy diễn hiệu quả từ phản hồi dựng sẵn. Cấu hình này thay cả prompt SR và quy tắc từ chối định dạng cũ. Ghi rõ hai thay đổi khi báo cáo.
