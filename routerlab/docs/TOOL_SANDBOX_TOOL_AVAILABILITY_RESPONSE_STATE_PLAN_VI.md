# Kế hoạch cập nhật danh sách tool và trạng thái phản hồi cho ToolSandbox

## Thay đổi harness

1. Thêm cấu hình opt-in `workflow.state_contract: current_state_v2` cho router E3 dùng evidence-only. Harness lấy tên tool mà API thực sự cấp theo từng role từ giao giữa tool của scenario và quyền của role. Router và executor cùng nhận `available_tools_by_role`; tool schema gửi cho executor vẫn theo role được chọn và ngân sách lượt hiện tại. Danh sách rỗng nghĩa là role đó không có tool. Router tiếp tục có thể chọn mọi role và `STOP`.
2. Thay cờ `final_response_ready` trong v2 bằng `coordination.response_status`. Cả router và executor đọc cùng trạng thái. Giữ cơ chế revision để một lượt người dùng, dữ liệu hoặc hành động mới có thể làm câu trả lời cũ mất hiệu lực. Khi có câu trả lời cuối hợp lệ, trạng thái đó được ưu tiên hơn đề nghị hỏi thêm.

| Giá trị | Điều kiện | Ý nghĩa cho router |
| --- | --- | --- |
| `answer_ready` | Có câu trả lời chờ gửi từ artifact `complete` | Cân nhắc `STOP` dựa trên bằng chứng |
| `blocker_ready` | Có lời giải thích chờ gửi từ artifact `infeasible` | Cân nhắc kết thúc nếu điều kiện chặn tồn tại ở cấp hệ thống |
| `clarification_needed` | Role chưa gửi một câu hỏi `needs_input` cho revision hiện tại và chưa có câu trả lời cuối | Chọn clarification nếu thông tin người dùng cung cấp có thể mở khóa yêu cầu |
| `none` | Chưa có phản hồi đủ điều kiện | Dựa vào evidence và tool đang có để đi tiếp |

3. Cập nhật prompt để các role có thể soạn câu trả lời khi có đủ bằng chứng. Phân biệt thiếu tool toàn hệ thống, thiếu tool ở role hiện tại và thiếu thông tin mà người dùng có thể bổ sung. Chỉ chia sẻ loại phản hồi, giữ nội dung nháp trong harness. Router tự quyết định `STOP` và harness áp dụng giới hạn lượt như v1. Giữ các cấu hình v1, evaluator, vai trò và quyền tool gốc để đối chiếu.

## Kiểm thử và pilot

1. Kiểm tra projection từ tool schema, danh sách rỗng, tool bị scenario cấm, bốn trạng thái phản hồi và tính nhất quán giữa router, executor và thông báo thực sự được gửi. Kiểm tra câu hỏi không xuất hiện lại sau lượt làm rõ, cập nhật dữ liệu làm cũ câu trả lời và `STOP` vẫn sử dụng đúng candidate. Chạy lại test ToolSandbox sẵn có.
2. Chạy Jev 1.14 và Liquid d1.3 Ultra trên 6 task mỗi router, seed 42. Chọn 4 task chung mà cả hai đã fail còn single agent đã pass, gồm kiểm tra cellular, tìm tên theo quan hệ và hai mẫu nhiệt độ Grand Canyon. Thêm hai mẫu thiếu tool xóa liên hệ cho Jev, kiểm tra Wi-Fi và tìm nhắc nhở sắp tới cho Liquid. Giữ checkpoint, backbone Qwen3.5-9B, budget 12 lượt executor, 16 tool call mỗi task, tối đa 7 mỗi lượt và evaluator của run gốc.
3. Báo end-task pass theo rubric, similarity chính thức, số câu trả lời được gửi, số lần chạm budget và các quyết định sau khi có đáp án, blocker hoặc yêu cầu làm rõ. Đây là pilot hồi cứu trên các ca fail đã biết. Kết quả mô tả recovery của hai thay đổi phối hợp trên các ca đó. Đo tác động riêng của mỗi thay đổi hoặc hiệu quả toàn bộ benchmark cần tập đánh giá và cấu hình đối chứng riêng.

## Lệnh chạy pilot

```powershell
python -m routerlab.cli toolsandbox run --config configs/toolsandbox/tool_response_pilot_jev114.yaml --run-id factual-insufficient-fail6-s42 --resume
python -m routerlab.cli toolsandbox run --config configs/toolsandbox/tool_response_pilot_liquid.yaml --run-id factual-insufficient-fail6-s42 --resume
```
