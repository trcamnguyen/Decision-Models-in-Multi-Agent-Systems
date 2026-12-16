# Protocol đánh giá ToolSandbox chính thức

Đánh giá dùng 129 task, seed 42, gồm 51 task thay đổi trạng thái, 50 task tra cứu và 28 task thiếu thông tin. ToolSandbox được pin tại `c8571d7854316d2e1c5f288e59fe1e34e53f6dd1`. Bảng chính gồm single agent cap 7, 13 dynamic router, Magentic-One và SkillOrchestra. Hai nhóm router dùng chung harness gồm 9 decision model và 4 LLM chọn action bằng JSON. SkillOrchestra dùng 73 task test giữ lại. [Inventory](../manifests/toolsandbox_inventory_s42.json) · [Thiết kế harness](TOOL_SANDBOX_OFFICIAL_DESIGN_VI.md) · [Bảng kết quả](results/toolsandbox_official/results-with-baselines.md)

## Phiên bản dùng trong báo cáo

| Thành phần | Harness v1 | Harness chính thức cap 7 |
|---|---|---|
| State | Hội thoại, kết quả tool và tín hiệu năng lực theo role. | `current_state_v3`, chế độ `evidence_only`, danh sách tool thực tế theo role, tiến độ và các tín hiệu lặp. |
| Bàn giao | Executor suy ra thao tác tiếp theo từ state và lịch sử. | `operation_handoff` lưu tool, tham số và điều kiện để tiếp tục thao tác. |
| Hội thoại và bằng chứng | Single agent và role làm rõ có thể hỏi người dùng. | Executor đang làm việc có thể hỏi trực tiếp. `operation_grounding` kiểm tra bằng chứng của một số đầu vào. Verifier đối chiếu bằng chứng đã lưu. |
| Tool lặp | Tool call diễn ra trong giới hạn của lượt. | `observe_tool_repeats` ghi nhận và cho tiếp tục trong budget. Với thao tác ghi trùng đã thành công, harness dùng lại kết quả và vẫn tính lần đề xuất. |
| Single agent | Có thể dùng ngân sách tool còn lại trong một dispatch. | Dùng cùng cap 7 với các role chuyên biệt và chuyển lịch sử tool sang lượt kế tiếp khi task còn mở. |
| Kết thúc | Single agent báo trạng thái và router có action `STOP`. | Single agent dừng khi có trạng thái hoàn thành phù hợp. Khi dynamic router chọn `STOP` sớm, harness có thể cho quyết định lại. |

Hai cấu hình dùng Qwen3.5-9B cho executor và user simulator. Ngân sách mỗi lần thử là 12 dispatch, 16 lượt đề xuất gọi tool, tối đa 7 tool call mỗi dispatch và 600 giây. Harness thử lại tối đa một lần với `executor_error`. So sánh chính thức đo khác biệt ở cấp hệ thống, bao gồm prompt theo role, quyền tool, handoff và policy.

## Chạy với cấu hình trong repository

Cài ToolSandbox theo [hướng dẫn môi trường](TOOL_SANDBOX_RUN_GUIDE_VI.md). Dùng `OPENROUTER_API_KEY` và `RAPID_API_KEY` trong `.env`. Chạy từ thư mục `routerlab`.

```powershell
python -m routerlab.cli toolsandbox preflight --config configs/toolsandbox/official_single_cap7.yaml --offline
python -m routerlab.cli toolsandbox run --config configs/toolsandbox/official_single_cap7.yaml --run-id official-cap7-s42
python scripts/prepare_toolsandbox_official_configs.py
python -m routerlab.cli toolsandbox run --config runs/toolsandbox/official-configs/nemotron.yaml --run-id official-cap7-s42
python -m routerlab.cli toolsandbox run --config runs/toolsandbox/official-configs/pplx.yaml --run-id official-cap7-s42
```

Thay `nemotron.yaml` hoặc `pplx.yaml` bằng tên trong [danh sách profile](../configs/toolsandbox/official_router_profiles.yaml). Các cấu hình chính thức chọn Maps Data3. Cấu hình v1 tự dùng backend upstream nếu không khai báo dịch vụ. Khi tiếp tục một run, giữ cấu hình và `--run-id` rồi thêm `--resume`. Chi tiết bản cập nhật dịch vụ, cache và giá Nemotron nằm trong [ghi chú Maps Data3](TOOL_SANDBOX_OFFICIAL_MAPS_REFRESH_VI.md).

## Cách đọc kết quả

ETP là chỉ số chính, dựa trên hậu điều kiện, phản hồi thực sự đã gửi và minefield. Similarity và milestone similarity lấy từ evaluator. Chi phí bao gồm executor, router và user simulator theo trace. Phí RapidAPI và chi phí học handbook thuộc phạm vi riêng. So sánh thời gian dựa trên trace, có thể chịu ảnh hưởng của dịch vụ ngoài và cache. [Rubric ETP](TOOL_SANDBOX_END_TASK_PASS_RUBRIC_V1_VI.md) · [Bảng và dữ liệu theo task](results/toolsandbox_official/results-with-baselines.md)

Tái lập các phép kiểm định trên 47 họ scenario bằng audit theo task đã công bố.

```powershell
python scripts/report_toolsandbox_grouped_inference.py --output runs/toolsandbox/grouped-inference.json
```

Trên 129 task, 13 router có ETP trung bình cao hơn single agent 3,22 điểm phần trăm, với KTC 95% từ −3,72 đến +9,76 điểm và `p = 0,379`. Các decision model nhanh hơn 4 LLM router sinh JSON trung bình 6,63 giây/task, với KTC 95% từ 4,48 đến 8,99 giây và `p Holm < 0,001`. Bằng chứng về ETP và lợi thế thời gian của nhóm decision model trước single agent vẫn còn bất định. [Kết quả kiểm định](results/toolsandbox_official/grouped-inference.json)

Các lệnh và số liệu của harness cũ nằm trong [hướng dẫn tái lập v1](TOOL_SANDBOX_V1_REPRODUCTION_VI.md).
