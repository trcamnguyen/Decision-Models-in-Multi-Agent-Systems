# Kết quả ToolSandbox với bàn giao thao tác

ETP là chỉ số chính. Similarity và milestone similarity lấy từ evaluator ToolSandbox. Token là tổng input và output của executor hoặc router. USD gồm phần user simulator được ghi trong trace và chưa tính phí RapidAPI. Thời gian lấy từ `solve_seconds`. Dấu ≈ đánh dấu thời gian ước tính đã công bố cho v1. [Rubric ETP](TOOL_SANDBOX_END_TASK_PASS_RUBRIC_V1_VI.md) · [Định dạng báo cáo v1](TOOL_SANDBOX_V1_PERFORMANCE_COST_REPORT_VI.md)

## Cùng 129 task, seed 42

Hai lượt chạy mới trên đủ 129 task dùng `operation_handoff`. Các dòng v1 và bàn giao bằng chứng cung cấp mốc lịch sử trên cùng manifest. [Audit v1](../runs/freeze-ts-20261214-timing/runs/router129/toolsandbox_results_129_audit.json) · [Audit bàn giao bằng chứng](../runs/freeze-ts-drex-max-v2-20261215/analysis/full129_audit.csv) · [Audit bàn giao thao tác](../runs/toolsandbox/operation-audit/paired129-audit.csv)

| Phương pháp | ETP | Thay đổi trạng thái | Tra cứu | Thiếu thông tin | Similarity | Milestone similarity | Similarity = 1 | Milestone similarity = 1 | Executor TB | Tool call TB | Token executor / router | USD | Giây/task |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Single agent · v1 | 60/129 (46,5%) | 28/51 | 28/50 | 4/28 | 0,6583 | 0,8134 | 21 | 41 | 2,05 | 11,02 | 4,943M / — | 0,43242 | ≈ 45,6 |
| PPLX · v1 | 61/129 (47,3%) | 34/51 | 26/50 | 1/28 | 0,6200 | 0,7905 | 19 | 41 | 3,56 | 5,10 | 2,188M / 1,040M | 0,19217 | ≈ 30,1 |
| Single agent · đối chứng đợt bàn giao bằng chứng | **65/129 (50,4%)** | 27/51 | 34/50 | 4/28 | 0,6414 | 0,8042 | 20 | 41 | 2,05 | 10,85 | 4,832M / — | 0,41421 | 24,30 |
| PPLX · bàn giao bằng chứng | 57/129 (44,2%) | 29/51 | 26/50 | 2/28 | 0,6715 | 0,7956 | 26 | 42 | 2,84 | 3,97 | 1,957M / 1,053M | 0,16852 | 15,78 |
| Drex Max v2 · bàn giao bằng chứng | 52/129 (40,3%) | 26/51 | 25/50 | 1/28 | 0,6286 | 0,7681 | 21 | 39 | 2,75 | 3,81 | 1,847M / 1,153M | 0,21876 | 21,59 |
| Single agent · bàn giao thao tác | 54/129 (41,9%) | 22/51 | 31/50 | 1/28 | 0,6374 | 0,7924 | 16 | 36 | 1,22 | 4,11 | 1,759M / — | 0,13987 | 9,43 |
| PPLX · bàn giao thao tác | **59/129 (45,7%)** | 25/51 | 31/50 | 3/28 | 0,6251 | 0,7957 | 15 | 37 | 2,73 | 3,71 | 1,850M / 1,017M | 0,14981 | 12,60 |

## Cùng 24 task xác nhận cho bản mới nhất

Tập này gồm 8 task mỗi nhóm. Hai dòng đầu lấy đúng 24 task ID từ lượt 129. Hai dòng sau là lượt chạy mới với `operation_handoff` và `operation_grounding`. Bản bổ sung mốc thời gian hiện có kết quả pilot. [Audit pilot 24](../runs/toolsandbox/operation-audit/calendar-validation24-s42-trace-audit.json) · [Manifest](../manifests/toolsandbox_calendar_validation24_s42.json)

| Phương pháp | ETP | Thay đổi trạng thái | Tra cứu | Thiếu thông tin | Similarity | Milestone similarity | Similarity = 1 | Milestone similarity = 1 | Executor TB | Tool call TB | Token executor / router | USD | Giây/task |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Single agent · bàn giao thao tác | 6/24 (25,0%) | 2/8 | 3/8 | 1/8 | 0,5382 | 0,7466 | 1 | 6 | 1,04 | 3,29 | 0,257M / — | 0,02087 | 7,21 |
| PPLX · bàn giao thao tác | 8/24 (33,3%) | 3/8 | 3/8 | 2/8 | 0,5074 | 0,7574 | 0 | 6 | 2,08 | 3,17 | 0,286M / 0,158M | 0,02338 | 9,71 |
| Single agent · thêm mốc thời gian | 9/24 (37,5%) | 3/8 | 5/8 | 1/8 | 0,5698 | 0,7781 | 1 | 6 | 2,42 | 6,00 | 0,490M / — | 0,04299 | 12,97 |
| PPLX · thêm mốc thời gian | **11/24 (45,8%)** | 3/8 | 6/8 | 2/8 | 0,5571 | 0,8071 | 1 | 7 | 2,13 | 4,08 | 0,314M / 0,165M | 0,02776 | 12,96 |

Mốc thời gian đi cùng mức tăng ba pass ở cả hai phương pháp. Trong cặp mới nhất, PPLX hơn hai pass và dùng ít lượt tool hơn khoảng 32%. Cả ba ca PPLX cứu được đều dùng một role. Hai ca có chuyển giữa các role đều fail. Trong ca gửi tin nhắn khi thiếu tool tra liên hệ, role thiết bị bật cellular đúng và role giao dịch quay lại đúng thao tác, nhưng số điện thoại được đoán từ trước. Việc bàn giao giữ nguyên cả đầu vào thiếu căn cứ. [Trace pilot mới nhất](../runs/freeze-ts-operation-calendar-20261216/runs/toolsandbox/operation_pplx/calendar-validation24-s42/public_trace.jsonl)

Trên cùng 24 task, cả 11 router chạy mới đạt 11–12 ETP so với 9 của single agent. Có 9 task được cả 11 router giải thành công, trong đó 7 task single agent cũng giải được. Liquid d1.3 Ultra, Gemini Decision 1, GPT-6 Luna Decisions và Clef 2 cùng đạt 12/24. [Bảng so sánh router và audit](../runs/toolsandbox/operation-audit/CALENDAR_V1_ROUTERS_RESULTS_VI.md)

## Cùng 30 task chẩn đoán với bàn giao thao tác

Tập này gồm 10 task mỗi nhóm. Đây là đợt dùng `operation_handoff` trước khi bổ sung `operation_grounding`. [Audit pilot 30](../runs/toolsandbox/operation-audit/pilot30-live-s42-trace-audit.json)

| Phương pháp | ETP | Thay đổi trạng thái | Tra cứu | Thiếu thông tin | Similarity | Milestone similarity | Similarity = 1 | Milestone similarity = 1 | Executor TB | Tool call TB | Token executor / router | USD | Giây/task |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Single agent | 11/30 (36,7%) | 3/10 | 8/10 | 0/10 | 0,6116 | 0,8449 | 7 | 14 | 1,40 | 4,60 | 0,469M / — | 0,03562 | 11,29 |
| PPLX | **13/30 (43,3%)** | 4/10 | 8/10 | 1/10 | 0,5827 | 0,8494 | 5 | 14 | 2,40 | 3,67 | 0,389M / 0,214M | 0,03120 | 13,30 |
| Drex Max v2 | 11/30 (36,7%) | 4/10 | 7/10 | 0/10 | 0,5811 | 0,8477 | 5 | 13 | 3,00 | 4,37 | 0,472M / 0,302M | 0,05411 | 16,95 |
| Gemini Decision 1 | 11/30 (36,7%) | 3/10 | 8/10 | 0/10 | 0,5563 | 0,8229 | 5 | 13 | 2,87 | 3,93 | 0,432M / 0,254M | 0,06112 | 15,90 |

Một ca Gemini gặp timeout ở tool ngoài. Bảng giữ kết quả đã quan sát trong trace. [Audit pilot 30](../runs/toolsandbox/operation-audit/pilot30-live-s42-trace-audit.json)

## Cùng 24 task xác nhận ban đầu với bàn giao thao tác

Tập này gồm 8 task thay đổi trạng thái, 12 task tra cứu và 4 task thiếu thông tin. [Audit đợt xác nhận ban đầu](../runs/toolsandbox/operation-audit/validation24-live-s42-trace-audit.json)

| Phương pháp | ETP | Thay đổi trạng thái | Tra cứu | Thiếu thông tin | Similarity | Milestone similarity | Similarity = 1 | Milestone similarity = 1 | Executor TB | Tool call TB | Token executor / router | USD | Giây/task |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Single agent | **10/24 (41,7%)** | 3/8 | 7/12 | 0/4 | 0,6964 | 0,8214 | 3 | 6 | 1,54 | 4,83 | 0,427M / — | 0,03265 | 10,29 |
| PPLX | **10/24 (41,7%)** | 3/8 | 7/12 | 0/4 | 0,6551 | 0,7801 | 4 | 7 | 3,50 | 4,96 | 0,496M / 0,239M | 0,04005 | 16,31 |
| DeepSeek · 4.096 token router | **10/24 (41,7%)** | 3/8 | 7/12 | 0/4 | 0,6441 | 0,7691 | 4 | 7 | 4,17 | 5,00 | 0,536M / 0,292M | 0,07772 | 30,73 |
| DeepSeek · 8.192 token router | 9/24 (37,5%) | 3/8 | 6/12 | 0/4 | 0,6317 | 0,7567 | 4 | 7 | 3,83 | 4,88 | 0,485M / 0,293M | 0,07896 | 31,90 |

## Đóng băng để so sánh router

Dùng bản sao đã chạy pilot mới nhất để đối chiếu Drex Max v2 với PPLX và single agent trên cùng 24 task. Giữ mốc thời gian quan sát được, pool, danh sách tool theo role, prompt, Qwen3.5-9B, user simulator, seed 42 và budget đã lưu. Với Drex, lấy cấu hình PPLX trong bản sao và đổi tên run cùng checkpoint router. Pilot Drex 30 ca ở trên thuộc bản bàn giao thao tác trước khi bổ sung mốc thời gian. [Cấu hình PPLX trong bản sao](../runs/freeze-ts-operation-calendar-20261216/configs/toolsandbox/calendar_validation_pplx.yaml) · [Mã băm và thiết lập pilot](../runs/freeze-ts-operation-calendar-20261216/runs/toolsandbox/operation_pplx/calendar-validation24-s42/shards/batch.json)

Khi đọc trace, kiểm tra role tiếp theo có dùng đúng tool, đối tượng và tham số có bằng chứng, thao tác có được thực hiện sau khi gỡ chặn, và hệ thống có dừng khi vẫn còn việc phải làm. Diễn giải mức tăng ETP theo cặp cùng harness. Nếu chọn bản có mốc thời gian cho bảng 129 task, chạy đủ 129 task cho các baseline và router theo chính cấu hình đó.
