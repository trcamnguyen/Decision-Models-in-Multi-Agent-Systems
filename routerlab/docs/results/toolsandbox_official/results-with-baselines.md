# ToolSandbox sau cập nhật Maps Data3 với các baseline điều phối

Magentic-One có đủ 129 task. SkillOrchestra được báo cáo trên 73 task test giữ lại sau khi học và chọn handbook. Bảng 73 task bên dưới dùng cùng `task_id` cho mọi phương pháp.

Hai baseline dùng vòng điều phối riêng. Cột token của chúng là worker và orchestrator. Chi phí gồm model executor/worker, router/orchestrator và user simulator theo trace, chưa tính RapidAPI hoặc chi phí học và chọn handbook. Thời gian hai baseline đã trừ chờ gửi request theo giới hạn chạy đồng thời. Các lượt Maps mới có cache nên số giây/task là số liệu mô tả theo từng giao thức.

Nemotron dùng checkpoint `nvidia/nemotron-3.5-decision-8b` trên OpenRouter Decisions API. Chi phí dùng giá thực tế ghi trong trace. Harness, backbone executor và budget lấy từ cấu hình đã đóng băng của các decision router.

## Kết quả trên tập đầy đủ và dòng tham chiếu SkillOrchestra

| Phương pháp | Tập | ETP | Thay đổi trạng thái | Tra cứu | Thiếu thông tin | Similarity | Milestone similarity | Similarity = 1 | Milestone similarity = 1 | Executor TB | Tool call TB | Token executor / router | USD | Giây/task |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Single agent cap 7 | 129 | 76/129 (58.9%) | 32/51 | 40/50 | 4/28 | 0.7196 | 0.8514 | 26 | 43 | 2.13 | 6.64 | 3.077M / — | 0.24534 | 17.36 |
| Baseten Mammoth 1 | 129 | 82/129 (63.6%) | 40/51 | 40/50 | 2/28 | 0.7775 | 0.9016 | 34 | 50 | 2.47 | 4.98 | 2.095M / 1.022M | 0.27871 | 14.14 |
| GPT-6 Luna (JSON) | 129 | 82/129 (63.6%) | 40/51 | 39/50 | 3/28 | 0.7464 | 0.8937 | 30 | 49 | 2.92 | 5.95 | 2.660M / 0.966M | 0.36839 | 20.97 |
| Qwen4 35B A3B | 129 | 82/129 (63.6%) | 39/51 | 38/50 | 5/28 | 0.7397 | 0.8870 | 29 | 48 | 2.26 | 5.79 | 2.420M / 0.898M | 0.28898 | 21.62 |
| DeepSeek | 129 | 82/129 (63.6%) | 38/51 | 41/50 | 3/28 | 0.7383 | 0.8856 | 29 | 48 | 2.25 | 5.60 | 2.369M / 0.959M | 0.29773 | 22.01 |
| Gemini Decision 1 | 129 | 81/129 (62.8%) | 37/51 | 41/50 | 3/28 | 0.7647 | 0.9043 | 29 | 47 | 2.36 | 5.48 | 2.348M / 0.995M | 0.30337 | 16.17 |
| Gemini 3.8 Flash | 129 | 80/129 (62.0%) | 38/51 | 40/50 | 2/28 | 0.7711 | 0.9028 | 31 | 48 | 2.29 | 5.59 | 2.402M / 0.823M | 0.96239 | 21.93 |
| GPT-6 Luna Decisions | 129 | 80/129 (62.0%) | 37/51 | 40/50 | 3/28 | 0.7624 | 0.9019 | 28 | 46 | 2.60 | 5.92 | 2.463M / 0.984M | 0.30863 | 15.66 |
| NVIDIA Nemotron 3.5 Decision 8B | 129 | 80/129 (62.0%) | 36/51 | 41/50 | 3/28 | 0.7569 | 0.8887 | 29 | 46 | 2.43 | 4.81 | 2.045M / 1.077M | 0.21812 | 14.87 |
| PPLX Decider v1.3 27B | 129 | 80/129 (62.0%) | 34/51 | 41/50 | 5/28 | 0.7330 | 0.8803 | 27 | 46 | 2.01 | 5.22 | 2.193M / 0.877M | 0.18700 | 14.46 |
| Jev 1.13 | 129 | 79/129 (61.2%) | 37/51 | 39/50 | 3/28 | 0.7731 | 0.8739 | 34 | 47 | 3.40 | 5.28 | 2.400M / 1.652M | 0.27599 | 15.52 |
| Liquid d1.3 Ultra | 129 | 79/129 (61.2%) | 38/51 | 39/50 | 2/28 | 0.7665 | 0.8983 | 32 | 49 | 2.33 | 5.16 | 2.142M / 1.106M | 0.23222 | 14.65 |
| Magentic-One | 129 | 79/129 (61.2%) | 36/51 | 36/50 | 7/28 | 0.7433 | 0.8440 | 30 | 43 | 3.42 | 6.64 | 4.520M / 3.872M | 5.88537 | 137.54 |
| Jev 1.14 | 129 | 78/129 (60.5%) | 38/51 | 38/50 | 2/28 | 0.7659 | 0.8899 | 31 | 47 | 3.26 | 5.66 | 2.515M / 1.616M | 0.28222 | 14.98 |
| Clef 2 | 129 | 77/129 (59.7%) | 35/51 | 41/50 | 1/28 | 0.7561 | 0.8957 | 29 | 47 | 2.51 | 4.92 | 2.078M / 0.996M | 0.41341 | 14.59 |
| SkillOrchestra | Test 73 | 48/73 (65.8%) | 19/27 | 22/32 | 7/14 | 0.7117 | 0.7939 | 14 | 20 | 2.63 | 3.40 | 0.769M / 1.092M | 1.19727 | 30.59 |

## Đối chiếu ghép cặp trên cùng 73 task test

| Phương pháp | Tập | ETP | Thay đổi trạng thái | Tra cứu | Thiếu thông tin | Similarity | Milestone similarity | Similarity = 1 | Milestone similarity = 1 | Executor TB | Tool call TB | Token executor / router | USD | Giây/task |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| NVIDIA Nemotron 3.5 Decision 8B | Test 73 | 50/73 (68.5%) | 22/27 | 26/32 | 2/14 | 0.7848 | 0.9081 | 16 | 25 | 2.60 | 4.90 | 1.134M / 0.634M | 0.12403 | 15.48 |
| Liquid d1.3 Ultra | Test 73 | 50/73 (68.5%) | 23/27 | 25/32 | 2/14 | 0.7792 | 0.9162 | 16 | 26 | 2.41 | 5.07 | 1.122M / 0.651M | 0.12410 | 12.63 |
| PPLX Decider v1.3 27B | Test 73 | 50/73 (68.5%) | 20/27 | 27/32 | 3/14 | 0.7685 | 0.9055 | 14 | 24 | 2.12 | 4.89 | 1.062M / 0.504M | 0.09206 | 12.64 |
| GPT-6 Luna Decisions | Test 73 | 49/73 (67.1%) | 22/27 | 25/32 | 2/14 | 0.7828 | 0.9198 | 15 | 25 | 2.56 | 5.77 | 1.283M / 0.540M | 0.16108 | 12.90 |
| Clef 2 | Test 73 | 48/73 (65.8%) | 21/27 | 26/32 | 1/14 | 0.7846 | 0.9216 | 15 | 25 | 2.40 | 5.14 | 1.151M / 0.541M | 0.22544 | 11.63 |
| Gemini Decision 1 | Test 73 | 48/73 (65.8%) | 21/27 | 26/32 | 1/14 | 0.7754 | 0.9123 | 15 | 25 | 2.36 | 5.23 | 1.196M / 0.549M | 0.15722 | 12.50 |
| Baseten Mammoth 1 | Test 73 | 48/73 (65.8%) | 23/27 | 25/32 | 0/14 | 0.7697 | 0.9067 | 17 | 27 | 2.79 | 4.86 | 1.111M / 0.622M | 0.15577 | 13.37 |
| Jev 1.14 | Test 73 | 48/73 (65.8%) | 22/27 | 24/32 | 2/14 | 0.7619 | 0.8989 | 15 | 25 | 3.22 | 5.33 | 1.218M / 0.880M | 0.14045 | 12.83 |
| GPT-6 Luna (JSON) | Test 73 | 48/73 (65.8%) | 22/27 | 24/32 | 2/14 | 0.7533 | 0.8903 | 15 | 25 | 2.92 | 5.84 | 1.392M / 0.534M | 0.19559 | 19.52 |
| DeepSeek | Test 73 | 48/73 (65.8%) | 21/27 | 26/32 | 1/14 | 0.7409 | 0.8778 | 15 | 25 | 2.21 | 5.45 | 1.184M / 0.512M | 0.14972 | 18.60 |
| SkillOrchestra | Test 73 | 48/73 (65.8%) | 19/27 | 22/32 | 7/14 | 0.7117 | 0.7939 | 14 | 20 | 2.63 | 3.40 | 0.769M / 1.092M | 1.19727 | 30.59 |
| Magentic-One | Test 73 | 47/73 (64.4%) | 22/27 | 22/32 | 3/14 | 0.7788 | 0.8473 | 19 | 24 | 3.38 | 6.48 | 2.459M / 2.148M | 3.30145 | 140.33 |
| Jev 1.13 | Test 73 | 47/73 (64.4%) | 22/27 | 24/32 | 1/14 | 0.7710 | 0.8806 | 17 | 25 | 3.30 | 5.34 | 1.248M / 0.889M | 0.14260 | 13.12 |
| Single agent cap 7 | Test 73 | 47/73 (64.4%) | 18/27 | 27/32 | 2/14 | 0.7450 | 0.8683 | 13 | 22 | 1.97 | 6.41 | 1.633M / — | 0.13106 | 15.91 |
| Gemini 3.8 Flash | Test 73 | 46/73 (63.0%) | 21/27 | 25/32 | 0/14 | 0.7738 | 0.9108 | 15 | 25 | 2.48 | 5.68 | 1.282M / 0.487M | 0.56004 | 20.71 |
| Qwen4 35B A3B | Test 73 | 45/73 (61.6%) | 21/27 | 23/32 | 1/14 | 0.7440 | 0.8810 | 15 | 25 | 2.33 | 5.36 | 1.193M / 0.505M | 0.14710 | 19.09 |

[Protocol](../../TOOL_SANDBOX_OFFICIAL_PROTOCOL_VI.md) · [Rubric ETP](../../TOOL_SANDBOX_END_TASK_PASS_RUBRIC_V1_VI.md) · [Điểm theo task](audit-with-baselines.csv) · [Số liệu tổng hợp](results-with-baselines.json) · [Kiểm định theo cụm](grouped-inference.json)
