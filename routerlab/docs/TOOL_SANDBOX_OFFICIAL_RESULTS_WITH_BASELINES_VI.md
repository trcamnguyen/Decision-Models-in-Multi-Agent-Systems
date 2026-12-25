# Kết quả ToolSandbox chính thức với hai baseline điều phối

> Dùng [ma trận hiện hành](../reports/thesis_current/README.md) và [khóa ToolSandbox](TOOLSANDBOX_REVIEW1_FREEZE_VI.md) cho khóa luận. [Bảng v1 sau Maps Data3](../reports/litemas_v1/README.md) và các bảng trước khi cập nhật Maps dưới đây là các mốc lịch sử.

[Bảng mới sau cập nhật Maps Data3](../runs/toolsandbox/official-maps-data3-s42-final/results-with-baselines.md) dùng audit theo task của hai baseline và có thêm phần đối chiếu ghép cặp trên cùng 73 task test.

Mười ba dòng đầu lấy từ báo cáo chính thức cap 7. Magentic-One dùng toàn bộ 129 task. SkillOrchestra dùng 13 task validation và 73 task test, không tính 43 task dùng học handbook. Validation là lượt chạy lại handbook đã chốt, trên tập từng dùng để chọn handbook. Dòng test riêng đo trên tập giữ lại.
[Protocol chính thức](TOOL_SANDBOX_OFFICIAL_PROTOCOL_VI.md) · [Rubric ETP](TOOL_SANDBOX_END_TASK_PASS_RUBRIC_V1_VI.md)

| Phương pháp | Tập | ETP | Thay đổi trạng thái | Tra cứu | Thiếu thông tin | Similarity | Milestone similarity | Similarity = 1 | Milestone similarity = 1 | Executor TB | Tool call TB | Token executor / router | USD | Giây/task |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Single agent cap 7 | 129 | 71/129 (55,0%) | 29/51 | 38/50 | 4/28 | 0,7033 | 0,8351 | 24 | 41 | 2,26 | 6,86 | 3,066M / — | 0,23504 | 15,97 |
| DeepSeek | 129 | 78/129 (60,5%) | 36/51 | 39/50 | 3/28 | 0,7250 | 0,8723 | 27 | 46 | 2,40 | 5,98 | 2,432M / 1,003M | 0,30171 | 21,64 |
| GPT-6 Luna (JSON) | 129 | 78/129 (60,5%) | 38/51 | 37/50 | 3/28 | 0,7318 | 0,8791 | 28 | 47 | 2,98 | 6,19 | 2,665M / 0,963M | 0,36259 | 20,01 |
| Baseten Mammoth 1 | 129 | 77/129 (59,7%) | 37/51 | 38/50 | 2/28 | 0,7426 | 0,8666 | 31 | 47 | 2,74 | 5,18 | 2,159M / 1,094M | 0,28821 | 13,80 |
| Gemini Decision 1 | 129 | 77/129 (59,7%) | 34/51 | 40/50 | 3/28 | 0,7460 | 0,8855 | 28 | 46 | 2,40 | 5,59 | 2,305M / 0,982M | 0,28914 | 13,06 |
| Qwen4 35B A3B | 129 | 77/129 (59,7%) | 36/51 | 36/50 | 5/28 | 0,7139 | 0,8612 | 27 | 46 | 2,47 | 5,98 | 2,466M / 0,980M | 0,30259 | 21,75 |
| Gemini 3.8 Flash | 129 | 77/129 (59,7%) | 35/51 | 40/50 | 2/28 | 0,7561 | 0,8879 | 29 | 46 | 2,27 | 5,77 | 2,386M / 0,810M | 0,93494 | 19,98 |
| PPLX Decider v1.3 27B | 129 | 76/129 (58,9%) | 32/51 | 39/50 | 5/28 | 0,7236 | 0,8709 | 25 | 44 | 2,13 | 5,55 | 2,301M / 0,905M | 0,19538 | 14,69 |
| GPT-6 Luna Decisions | 129 | 76/129 (58,9%) | 34/51 | 39/50 | 3/28 | 0,7442 | 0,8837 | 26 | 44 | 2,71 | 6,19 | 2,524M / 1,008M | 0,31130 | 14,28 |
| Liquid d1.3 Ultra | 129 | 75/129 (58,1%) | 35/51 | 38/50 | 2/28 | 0,7581 | 0,8899 | 30 | 47 | 2,43 | 5,39 | 2,193M / 1,133M | 0,23428 | 13,64 |
| Jev 1.13 | 129 | 74/129 (57,4%) | 35/51 | 37/50 | 2/28 | 0,7556 | 0,8641 | 31 | 45 | 3,57 | 5,55 | 2,470M / 1,687M | 0,27874 | 14,48 |
| Jev 1.14 | 129 | 74/129 (57,4%) | 35/51 | 37/50 | 2/28 | 0,7425 | 0,8665 | 29 | 45 | 3,54 | 5,86 | 2,576M / 1,713M | 0,28842 | 14,46 |
| Clef 2 | 129 | 74/129 (57,4%) | 33/51 | 40/50 | 1/28 | 0,7386 | 0,8782 | 27 | 45 | 2,74 | 4,98 | 2,076M / 1,049M | 0,42250 | 12,34 |
| Magentic-One | 129 | 79/129 (61,2%) | 36/51 | 36/50 | 7/28 | 0,7433 | 0,8440 | 30 | 43 | 3,42 | 6,64 | 4,520M / 3,872M | 5,88537 | 137,54 |
| SkillOrchestra | Val + test (86) | 56/86 (65,1%) | 25/35 | 23/33 | 8/18 | 0,7194 | 0,8008 | 17 | 24 | 2,64 | 3,53 | 1,049M / 1,302M | 1,44411 | 31,75 |

Token baseline lần lượt là token worker và orchestrator. USD gồm phí model worker, orchestrator và user simulator của các trace được chấm. Phí RapidAPI, học handbook, chọn handbook và chấm ETP tính riêng. Giây/task của baseline trừ thời gian chờ tới lượt gửi request do giới hạn chạy song song.

Hai baseline dùng vòng điều phối riêng. Chúng dùng Qwen3.5-9B cho worker và user simulator, Gemini 3.8 Flash cho orchestrator, cùng ToolSandbox và ngân sách cấp task là 12 dispatch, 16 tool call. Giới hạn 7 tool call mỗi dispatch áp dụng cho harness chính thức. Số liệu đo hiệu quả ở cấp hệ thống.

Magentic-One và validation của SkillOrchestra dùng Maps Data3. Với SkillOrchestra test, 7 mẫu bị HTTP 403 ở endpoint Maps cũ đã chạy lại trên Maps Data3 và ghi đè trong run test. Chi phí và thời gian của 7 mẫu lấy từ trace thay thế. Số liệu phản ánh dịch vụ bên ngoài khả dụng ở từng lượt chạy.

ETP baseline dùng lại quy tắc của báo cáo chính thức cho thao tác và tra cứu. Các ca thiếu thông tin được đối chiếu với rubric, tool event và lời đáp đã gửi. Có 26 ca được rà soát trực tiếp.

## SkillOrchestra theo split

| Phương pháp | Tập | ETP | Thay đổi trạng thái | Tra cứu | Thiếu thông tin | Similarity | Milestone similarity | Similarity = 1 | Milestone similarity = 1 | Executor TB | Tool call TB | Token executor / router | USD | Giây/task |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| SkillOrchestra | Validation (13) | 8/13 (61,5%) | 6/8 | 1/1 | 1/4 | 0,7629 | 0,8398 | 3 | 4 | 2,69 | 4,31 | 0,280M / 0,210M | 0,24683 | 38,25 |
| SkillOrchestra | Test (73) | 48/73 (65,8%) | 19/27 | 22/32 | 7/14 | 0,7117 | 0,7939 | 14 | 20 | 2,63 | 3,40 | 0,769M / 1,092M | 1,19727 | 30,59 |

## Đối chiếu trên cùng 73 task test

| Phương pháp | ETP | Similarity | Milestone similarity | USD | USD/task |
|---|---:|---:|---:|---:|---:|
| PPLX Decider v1.3 27B | 49/73 (67,1%) | 0,7632 | 0,9002 | 0,09591 | 0,00131 |
| Liquid d1.3 Ultra | 49/73 (67,1%) | 0,7735 | 0,9105 | 0,12630 | 0,00173 |
| GPT-6 Luna Decisions | 48/73 (65,8%) | 0,7724 | 0,9093 | 0,17346 | 0,00238 |
| SkillOrchestra | 48/73 (65,8%) | 0,7117 | 0,7939 | 1,19727 | 0,01640 |
| Jev 1.14 | 47/73 (64,4%) | 0,7524 | 0,8894 | 0,14731 | 0,00202 |
| Gemini Decision 1 | 47/73 (64,4%) | 0,7658 | 0,9028 | 0,15930 | 0,00218 |
| GPT-6 Luna (JSON) | 47/73 (64,4%) | 0,7515 | 0,8885 | 0,19579 | 0,00268 |
| Clef 2 | 47/73 (64,4%) | 0,7751 | 0,9121 | 0,24468 | 0,00335 |
| Magentic-One | 47/73 (64,4%) | 0,7788 | 0,8473 | 3,30145 | 0,04523 |
| DeepSeek | 46/73 (63,0%) | 0,7241 | 0,8611 | 0,15713 | 0,00215 |
| Baseten Mammoth 1 | 46/73 (63,0%) | 0,7472 | 0,8841 | 0,16975 | 0,00233 |
| Gemini 3.8 Flash | 46/73 (63,0%) | 0,7670 | 0,9040 | 0,56844 | 0,00779 |
| Single agent cap 7 | 45/73 (61,6%) | 0,7268 | 0,8501 | 0,12539 | 0,00172 |
| Jev 1.13 | 45/73 (61,6%) | 0,7472 | 0,8705 | 0,15201 | 0,00208 |
| Qwen4 35B A3B | 44/73 (60,3%) | 0,7263 | 0,8633 | 0,15490 | 0,00212 |

[Audit baseline theo từng task](../runs/toolsandbox/native-systems/paired-s42/official-baseline-metrics-audit.json) · [Trace validation SkillOrchestra](../runs/toolsandbox/native-systems/paired-s42/skillorchestra-validation-maps-data3/public_trace.jsonl) · [Trace test SkillOrchestra](../runs/toolsandbox/native-systems/paired-s42/skillorchestra/public_trace.jsonl) · [Danh sách mẫu thay thế](../runs/toolsandbox/native-systems/paired-s42/skillorchestra/maps_data3_replacements.json) · [Trace Magentic-One 129 task](../runs/toolsandbox/native-systems/paired-s42/magentic-one-full129-maps-data3/public_trace.jsonl)
