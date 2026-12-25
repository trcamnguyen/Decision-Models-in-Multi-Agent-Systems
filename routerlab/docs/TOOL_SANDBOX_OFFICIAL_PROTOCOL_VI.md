# ToolSandbox trong báo cáo chính thức

> [LiteMAS v1](LITEMAS_FRAMEWORK_V1_VI.md) sử dụng cùng môi trường, `current_state_v3`, sáu vai trò và giới hạn 12/16/7. [Adapter v1](../src/routerlab/litemas/toolsandbox.py) bổ sung screening trước khi chuyển phản hồi worker sang dispatcher. Không gán nhãn LiteMAS cho kết quả E3 lịch sử.

Bảng chính thức so sánh single agent cap 7 và 12 cấu hình dynamic router trên cùng 129 task, seed 42. Tập đánh giá gồm 51 task thay đổi trạng thái, 50 task tra cứu và 28 task thiếu thông tin. Các executor và user simulator dùng Qwen3.5-9B. Mỗi task có tối đa 12 dispatch và 16 tool call. Single agent và các role chuyên biệt đều có tối đa 7 tool call mỗi dispatch. ToolSandbox được pin tại `c8571d7854316d2e1c5f288e59fe1e34e53f6dd1`. [Manifest 129 task](../manifests/toolsandbox_inventory_s42.json)

## Thay đổi so với harness v1

| Thành phần | Harness v1 | Harness dùng trong báo cáo chính thức |
|---|---|---|
| State và tool khả dụng | Router nhận hội thoại, state, kết quả tool, các nhóm năng lực theo role và tín hiệu phản hồi sẵn sàng. | `current_state_v3` cung cấp trạng thái thiết bị, bằng chứng, kết quả lượt gần nhất và danh sách tool thực tế theo role trong scenario. Router nhận `completion`, `next_operation` và phản hồi chờ gửi khi có. |
| Bàn giao thao tác | Executor suy ra thao tác cần tiếp tục từ state và lịch sử lỗi. | `operation_handoff` giữ tên tool, tham số ban đầu và điều kiện đang chặn. Sau khi sửa điều kiện, executor có tool phù hợp có thể thử lại đúng thao tác. |
| Hỏi làm rõ | Single agent và role làm rõ có thể gửi câu hỏi trực tiếp. | Executor đang làm việc có thể gửi câu hỏi khi thiếu dữ kiện. Phản hồi của người dùng được cập nhật cho lượt sau. |
| Vai trò và thông tin thời gian | Nhóm gồm sáu role. Verifier có các tool đọc. | Giữ sáu role và cùng backbone. Verifier đối chiếu bằng chứng đã ghi. `operation_grounding` cung cấp mốc thời gian lấy từ tool và kiểm tra một số đầu vào thiếu bằng chứng, như tọa độ và thời điểm lời nhắc. |
| Gọi lặp và ghi trùng | Tool call diễn ra trong ngân sách của lượt. | `observe_tool_repeats` ghi nhận lượt lặp. Executor dùng tiếp ngân sách còn lại. Với thao tác ghi trùng đã thành công, harness dùng lại kết quả và vẫn tính lượt đề xuất vào ngân sách. |
| Single agent qua nhiều dispatch | Single agent có thể dùng toàn bộ ngân sách tool còn lại trong một dispatch. | `single_agent_dispatch_cap` đặt cùng giới hạn 7 như các role chuyên biệt. Khi chạm cap và task còn mở, single agent mang lịch sử tool sang dispatch kế tiếp. |
| Kết thúc | Single agent báo `complete` hoặc `infeasible`. Router chọn `STOP` để kết thúc. | Single agent dừng khi harness nhận `reply_ready` hoặc `action_completed` từ tiến trình thực hiện. Router vẫn chọn `STOP`. Harness có thể từ chối một quyết định dừng sớm và cho router quyết định lại. |

So sánh chính thức đo hiệu quả của hai hệ thống dưới cùng giới hạn tool. Chênh lệch bao gồm ảnh hưởng của prompt, tool theo role, bàn giao và chính sách định tuyến. Phép ablation single agent dùng toàn bộ ngân sách còn lại trong một lượt đạt 69/129 pass với $0,37228, so với 71/129 và $0,23504 của baseline cap 7.

## Chạy lại

Cài môi trường theo [hướng dẫn ToolSandbox](TOOL_SANDBOX_RUN_GUIDE_VI.md). Khai báo `OPENROUTER_API_KEY` và `RAPID_API_KEY` trong `.env`. Từ thư mục `routerlab`, dùng các lệnh PowerShell sau.

```powershell
python -m routerlab.cli toolsandbox preflight --config configs/toolsandbox/official_single_cap7.yaml
python -m routerlab.cli toolsandbox run --config configs/toolsandbox/official_single_cap7.yaml --run-id full129-single-cap7-observe-s42
python scripts/prepare_toolsandbox_official_configs.py
python -m routerlab.cli toolsandbox run --config runs/toolsandbox/official-configs/pplx.yaml --run-id full129-observe-repeats-s42
```

Script tạo 12 cấu hình router từ [danh sách profile chính thức](../configs/toolsandbox/official_router_profiles.yaml). Dùng tên YAML tương ứng cho từng router. Để tiếp tục một run, giữ nguyên đường dẫn cấu hình và `--run-id`, rồi thêm `--resume`.

## Kết quả chính thức

Bảng cập nhật dùng 18 lượt Maps Data3 mới và 111 trace gốc cho mỗi phương pháp đã chạy trước đó. Bảng bên dưới ghi kết quả trước đợt cập nhật. [Bảng mở rộng với Magentic-One và SkillOrchestra](../runs/toolsandbox/official-maps-data3-s42-final/results-with-baselines.md) · [Cách tạo bảng và chạy Nemotron](TOOL_SANDBOX_OFFICIAL_MAPS_REFRESH_VI.md)

ETP được chấm theo từng task bằng hậu điều kiện, phản hồi đến người dùng và minefield. Similarity lấy từ evaluator ToolSandbox. Token gồm tổng input và output của executor hoặc router. Chi phí gồm executor, router và user simulator được ghi trong trace, chưa gồm RapidAPI. Thời gian lấy từ 129 trace hiện hành của mỗi cấu hình, gồm bản ghi đã thay thế cho hai lượt bị lỗi RapidAPI. [Rubric ETP](TOOL_SANDBOX_END_TASK_PASS_RUBRIC_V1_VI.md)

| Phương pháp | ETP | Thay đổi trạng thái | Tra cứu | Thiếu thông tin | Similarity | Milestone similarity | Similarity = 1 | Milestone similarity = 1 | Executor TB | Tool call TB | Token executor / router | USD | Giây/task |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Single agent cap 7 | 71/129 (55,0%) | 29/51 | 38/50 | 4/28 | 0,7033 | 0,8351 | 24 | 41 | 2,26 | 6,86 | 3,066M / — | 0,23504 | 15,97 |
| DeepSeek | 78/129 (60,5%) | 36/51 | 39/50 | 3/28 | 0,7250 | 0,8723 | 27 | 46 | 2,40 | 5,98 | 2,432M / 1,003M | 0,30171 | 21,64 |
| GPT-6 Luna (JSON) | 78/129 (60,5%) | 38/51 | 37/50 | 3/28 | 0,7318 | 0,8791 | 28 | 47 | 2,98 | 6,19 | 2,665M / 0,963M | 0,36259 | 20,01 |
| Baseten Mammoth 1 | 77/129 (59,7%) | 37/51 | 38/50 | 2/28 | 0,7426 | 0,8666 | 31 | 47 | 2,74 | 5,18 | 2,159M / 1,094M | 0,28821 | 13,80 |
| Gemini Decision 1 | 77/129 (59,7%) | 34/51 | 40/50 | 3/28 | 0,7460 | 0,8855 | 28 | 46 | 2,40 | 5,59 | 2,305M / 0,982M | 0,28914 | 13,06 |
| Qwen4 35B A3B | 77/129 (59,7%) | 36/51 | 36/50 | 5/28 | 0,7139 | 0,8612 | 27 | 46 | 2,47 | 5,98 | 2,466M / 0,980M | 0,30259 | 21,75 |
| Gemini 3.8 Flash | 77/129 (59,7%) | 35/51 | 40/50 | 2/28 | 0,7561 | 0,8879 | 29 | 46 | 2,27 | 5,77 | 2,386M / 0,810M | 0,93494 | 19,98 |
| PPLX Decider v1.3 27B | 76/129 (58,9%) | 32/51 | 39/50 | 5/28 | 0,7236 | 0,8709 | 25 | 44 | 2,13 | 5,55 | 2,301M / 0,905M | 0,19538 | 14,69 |
| GPT-6 Luna Decisions | 76/129 (58,9%) | 34/51 | 39/50 | 3/28 | 0,7442 | 0,8837 | 26 | 44 | 2,71 | 6,19 | 2,524M / 1,008M | 0,31130 | 14,28 |
| Liquid d1.3 Ultra | 75/129 (58,1%) | 35/51 | 38/50 | 2/28 | 0,7581 | 0,8899 | 30 | 47 | 2,43 | 5,39 | 2,193M / 1,133M | 0,23428 | 13,64 |
| Jev 1.13 | 74/129 (57,4%) | 35/51 | 37/50 | 2/28 | 0,7556 | 0,8641 | 31 | 45 | 3,57 | 5,55 | 2,470M / 1,687M | 0,27874 | 14,48 |
| Jev 1.14 | 74/129 (57,4%) | 35/51 | 37/50 | 2/28 | 0,7425 | 0,8665 | 29 | 45 | 3,54 | 5,86 | 2,576M / 1,713M | 0,28842 | 14,46 |
| Clef 2 | 74/129 (57,4%) | 33/51 | 40/50 | 1/28 | 0,7386 | 0,8782 | 27 | 45 | 2,74 | 4,98 | 2,076M / 1,049M | 0,42250 | 12,34 |

Các số liệu này mô tả một lượt ghép cặp trên 129 task. PPLX đạt thêm 5 pass và chi phí thấp hơn khoảng 17% so với single agent cap 7. Mức chênh lệch là quan sát ở cấp cấu hình.
