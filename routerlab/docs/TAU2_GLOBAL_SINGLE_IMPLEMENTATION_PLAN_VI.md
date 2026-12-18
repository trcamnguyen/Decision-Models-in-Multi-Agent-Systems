# Kế hoạch triển khai Global Single trên τ²-Bench

> Bản lưu theo giai đoạn. Các đường dẫn trace nội bộ đã lược bỏ. Xem [báo cáo tổng hợp](TAU2_DEVELOPMENT_REPORT_VI.md) và [hướng dẫn bản công khai](TAU2_REPRODUCTION_VI.md).

## 1. Phạm vi và đối chứng

Chạy một Qwen3.5-2B trên Modal với cùng ngữ cảnh nghiệp vụ ba miền. Không dùng router, không cung cấp nhãn miền đang chạy, ID, tên file, persona ẩn, đáp án, chỉ tiêu chấm hay tool riêng của caller trong chế độ hội thoại. Gọi mô hình qua giao diện tương thích OpenAI, tắt thinking, temperature 0, top_p 1, 512 token đầu ra mỗi lượt. Giữ giới hạn 150 bước, 10 lỗi, 900 giây mỗi episode và enforce_communication_protocol=False. Khởi tạo trạng thái mới cho mỗi task. Đây là baseline Global Single tùy chỉnh. Native Single được giữ nguyên.

## 2. Mẫu và kiểm tra dữ liệu

1. Chọn 15 Airline và 15 Retail trong các tập pilot24 cũ bằng cùng quy tắc phân tầng và xếp hạng SHA-256, seed 42. Kiểm tra từng tập con, không lấy test. Retail tránh cả Official50. Giữ nguyên 24 Telecom. Ghi manifest riêng, không ghi đè pilot trước.
2. Dùng bản tiếng Anh của checkout đã ghim, đối chiếu mã task, băm tệp nguồn và bản ràng buộc ngôn ngữ gốc. Định danh cặp bằng miền và ID. Chạy một trial mỗi chế độ trên cùng 54 task.
3. Trộn thứ tự theo seed cố định. Lưu lịch và cấu hình chạy trước khi gọi model.

## 3. Hai chế độ

| Chế độ | Đầu vào và quyền điều khiển | Kết thúc và đánh giá |
|---|---|---|
| Hội thoại, tên chạy dual | DeepSeek V4.1 Flash 1214 qua Together. Chỉ Telecom thực sự dual-control với tool thiết bị ở caller. Airline và Retail là hội thoại với người dùng không có tool. | Giữ orchestrator, chính sách, caller và evaluator của từng miền. |
| No-User, tên chạy no_user | Telecom dùng ticket và quyền điều khiển thiết bị theo solo gốc. Airline và Retail không hỗ trợ solo gốc. Dựng ticket chỉ từ nội dung yêu cầu, thông tin khách biết hoặc thiếu và điều kiện của khách. Không dùng hành động tham chiếu để tạo ticket. Không có lượt suy luận của caller. | Agent gọi done. Cho phép ghi câu trả lời cuối trong ticket để kiểm tra nội dung. Đánh giá Telecom theo solo gốc. Với hai miền còn lại dùng kiểm tra môi trường và nội dung gốc trên lịch sử một phía, báo cáo riêng là biến thể tùy chỉnh. |

Ở chế độ ticket tùy chỉnh, coi yêu cầu ghi trên ticket là chấp thuận trước cho đúng thao tác trong phạm vi khách đã nêu. Nếu thiếu lựa chọn hoặc cần quyết định mới của khách, agent phải dừng và nêu phần còn thiếu. Không suy diễn đồng ý ngoài phạm vi. Các task phụ thuộc thương lượng có thể không tương đương hội thoại.

## 4. Giao diện và cách ly

- Mọi task trong cùng chế độ nhận cùng thứ tự ba policy, cùng schema tool có tiền tố miền. Chỉ hội thoại hoặc ticket thay đổi. Không lọc tool theo miền thật trước suy luận.
- Ánh xạ lời gọi hợp lệ về tên native tại ranh giới thực thi. Lời gọi khác miền hoặc không có tiền tố trả lỗi, không chuyển ngầm, không chạm DB của miền khác. Giữ tên gốc model chọn để kiểm toán.
- Giữ hệ thống đánh giá native theo từng loại reward. Nếu cần chấm NL Assertion dùng GPT-5.4 Mini qua OpenRouter, ghi rõ khác biệt đường dẫn dịch vụ. Không gửi khóa vào trace.
- Chạy kiểm tra offline cho mọi task trước khi chạy thật. Kiểm tra ticket không rò đáp án, bộ tool, quyền riêng tư caller, không có user trong No-User, hành vi sai miền và kết thúc. Đo trên một nhóm nhỏ rồi tiếp tục khi model và provider đã được xác minh.

## 5. Lưu kết quả và kết luận

Lưu trace theo mode và episode, cho phép tiếp tục các task còn thiếu. Giữ mọi reward đã chấm kể cả max_steps. Lưu riêng lỗi hạ tầng, tái chấm từ trace nếu chỉ lỗi dịch vụ chấm. Báo cáo pass theo miền, tổng, lý do kết thúc, số lời gọi sai miền, token và chi phí. So sánh cặp theo task. Không gộp 108 lượt thành 108 mẫu độc lập và không so trực tiếp kết quả tùy chỉnh với leaderboard. Không sửa harness hay lịch sử chạy Telecom trước.

## 6. Cách tái lập trên Windows

Chạy từ gốc ChatDev. Cần deployment Qwen 2B đã ghim, biến MODAL_PROXY_TOKEN và OPENROUTER_API_KEY cho lượt thật. Trình chạy nạp tệp môi trường cục bộ. Không đưa khóa vào câu lệnh. Kiểm tra offline không gọi model.

```powershell
$env:TAU2_ROOT = (Resolve-Path '..\tau2-bench').Path
$env:PYTHONPATH = (Resolve-Path routerlab/src).Path
$env:LITELLM_LOCAL_MODEL_COST_MAP = 'True'
$env:LOGURU_LEVEL = 'CRITICAL'
$py = Join-Path $env:TAU2_ROOT '.venv\Scripts\python.exe'
& $py -B -X utf8 routerlab/tests/test_tau2_global.py -v
& $py -B -X utf8 routerlab/scripts/run_tau2_global_single.py
& $py -B -X utf8 routerlab/scripts/run_tau2_global_single.py --run --jobs 5
& $py -B -X utf8 routerlab/scripts/run_tau2_global_single.py --run --mode no_user --ticket-choice auto --jobs 5
& $py -B -X utf8 routerlab/scripts/summarize_tau2_global_single.py
```

Tệp kết quả nằm ở `routerlab/runs/tau2_global/single-qwen35-2b-pilot54-s42`. Chạy tuần tự để hạn chế bộ nhớ trên Windows. Cùng giao thức thì bỏ qua kết quả đã chấm và dùng lại trajectory đã có. Với lịch sử chạy ban đầu, giữ protocol.json và các phiên bản giao thức trong cùng thư mục để đối chiếu chuyển đổi. Bộ tổng hợp yêu cầu đủ ba thư mục dual, no_user và no_user_auto. Mỗi thư mục dùng cùng danh sách 54 task.

## 7. Các điều chỉnh sau khi chạy thử

- Qwen yêu cầu đầu vào có vai user. Tách ticket khỏi system prompt, đưa vào duy nhất một thông điệp tĩnh bên trong đầu vào model. Lịch sử môi trường No-User không có tin nhắn user.
- Airline dùng đúng bộ chấm Communicate qua GPT-5.5 trên OpenRouter, giới hạn 2.048 token. Retail dùng GPT-5.4 Mini. Không thay đổi tiêu chí thành công khi đổi đường gọi. Các lỗi dịch vụ không bị quy thành task trượt.
- Kết quả chính No-User giữ `tool_choice=required` theo cách gọi của LLMSoloAgent. Chạy thêm bản chẩn đoán `auto` trên toàn bộ danh sách do lỗi thừa tham số ở hàm rỗng. Cả hai giữ lệnh done và tiêu chí dừng solo. Văn bản thường làm kết thúc với agent_error. Không lấy kết quả tốt hơn của từng cặp.
- Khi hết ngữ cảnh do lịch sử dài, bảo toàn lịch sử đã có và dùng lý do kết thúc context_window_exceeded của τ²-Bench. Không cắt lịch sử, không yêu cầu model trả lời lại để thay điểm.
