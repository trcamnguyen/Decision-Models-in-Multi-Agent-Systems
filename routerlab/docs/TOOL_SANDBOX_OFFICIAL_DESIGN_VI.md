# Thiết kế ToolSandbox chính thức

Harness đánh giá các chính sách chọn executor và `STOP` trên 129 scenario ToolSandbox, seed 42. Các lượt chọn executor diễn ra tuần tự. Mỗi dispatch gọi một role, sau đó trả quyền điều phối về router. Qwen3.5-9B qua OpenRouter là backbone chung cho các executor và user simulator. [Protocol và lệnh chạy](TOOL_SANDBOX_OFFICIAL_PROTOCOL_VI.md) · [Bảng kết quả](results/toolsandbox_official/results-with-baselines.md)

## Pool và phạm vi tool

| Role | Trách nhiệm |
|---|---|
| `clarification_specialist` | Làm rõ thông tin thiếu qua hội thoại. |
| `personal_context_retriever` | Đọc liên hệ, tin nhắn và nhắc nhở để xác định đối tượng hoặc tham số. |
| `world_information_retriever` | Tra cứu địa điểm, thời tiết, thời gian và các dữ liệu bên ngoài. |
| `device_state_recovery_specialist` | Đọc và điều chỉnh Wi-Fi, cellular, location service hoặc low battery mode khi cần khôi phục khả năng dùng tool. |
| `transactional_action_executor` | Thực hiện thao tác ghi như gửi tin, cập nhật liên hệ hoặc tạo nhắc nhở. |
| `outcome_verifier` | Đối chiếu hậu điều kiện với bằng chứng đã có và soạn phản hồi khi cần. |

Tool thực sự được cấp là giao giữa tool của role và danh sách được phép trong scenario, sau khi áp dụng danh sách cấm. Single agent có toàn bộ tool của scenario trong phạm vi harness. Các model nhận tên tool khả dụng cụ thể và chỉ thực thi qua môi trường ToolSandbox. [Danh sách role và tool](../src/routerlab/toolsandbox/contracts.py) · [Môi trường thực thi](../src/routerlab/toolsandbox/official.py)

## Luồng thông tin và quyền kết thúc

```mermaid
flowchart TD
    A[Hội thoại, trạng thái thiết bị và kết quả tool] --> B[Router nhận current_state_v3]
    B --> C[Chọn một role]
    C --> D[Executor nhận state và tool của role]
    D --> E[Thực thi tool hoặc hỏi người dùng]
    E --> F[Cập nhật bằng chứng, blocker, thao tác chờ và phản hồi]
    F --> B
    B --> G[Chọn STOP]
    G --> H[Harness kiểm tra điều kiện và gửi phản hồi đủ điều kiện]
```

- Router nhận `current_state_v3` ở chế độ `evidence_only`. Input gồm hội thoại, trạng thái thiết bị đã quan sát, bằng chứng tool, `completion`, `next_operation`, tool theo role, ngân sách và các tín hiệu `same_role_streak` và `no_progress_streak`. Router chọn một trong sáu role hoặc `STOP` qua hợp đồng `choice` hay cùng tập hành động ở dạng JSON.
- Executor nhận bằng chứng và trạng thái dùng được cho role. `operation_handoff` mang theo tên tool, tham số và điều kiện đang chặn. Sau khi điều kiện được sửa, role có tool phù hợp có thể tiếp tục thao tác. `operation_grounding` kiểm tra bằng chứng của một số đầu vào như tọa độ và mốc thời gian.
- Khi cần làm rõ, executor có thể hỏi trực tiếp. Phản hồi của user simulator được ghi vào hội thoại cho các lượt sau. Hàm kết thúc dùng kết quả thực thi và trạng thái phản hồi để xác định điều kiện gửi. Khi router chọn `STOP` sớm, harness có thể cho router quyết định lại.
- Cả hai hệ thống có tối đa 12 dispatch, 16 lượt đề xuất gọi tool mỗi task, 7 mỗi dispatch và 600 giây mỗi lần thử. Single agent chuyển tiếp lịch sử tool khi hết cap 7 và task còn mở. Quy tắc `observe_tool_repeats` ghi lượt lặp và cho chạy trong budget. Với thao tác ghi trùng đã thành công, harness dùng lại kết quả để tránh ghi hai lần và vẫn tính lượt đề xuất đó.

Môi trường giữ evaluator Milestone/Minefield của ToolSandbox. ETP dựa trên hậu điều kiện và phản hồi đã đến người dùng. Trace cấu hình chính thức giữ parser đã dùng khi chấm, kể cả cách xử lý blocker thiếu nguồn tọa độ. Bản sửa parser từ pilot là một phép thử riêng. [Rubric ETP](TOOL_SANDBOX_END_TASK_PASS_RUBRIC_V1_VI.md) · [Vòng điều phối](../src/routerlab/toolsandbox/workflow.py)

## Phạm vi so sánh

Single agent cap 7 và 13 router dùng cùng inventory, backbone, giới hạn tool và evaluator. So sánh ở cấp hệ thống đi kèm prompt theo role, phân quyền tool và cơ chế bàn giao. Magentic-One và SkillOrchestra giữ vòng điều phối riêng. SkillOrchestra được đánh giá trên 73 task test giữ lại, nên bảng đối chiếu với baseline này dùng đúng 73 task cho mọi phương pháp. [Thiết kế hai baseline](TOOL_SANDBOX_NATIVE_SYSTEMS_VI.md) · [Bảng đối chiếu](results/toolsandbox_official/results-with-baselines.md)
