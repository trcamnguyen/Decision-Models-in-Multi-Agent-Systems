# LiteMAS v1 · Ma trận và kết quả đã đối chiếu

[Hướng dẫn cho nhóm](../../docs/LITEMAS_TEAM_VI.md) · [51 ô và phí từng ô](matrix.csv) · [Kết quả đã có](results.csv) · [Theo task](paired.csv) · [Dự toán](budget.csv) · [Kiểm tra](checks.json)

Mỗi hàng là một cấu hình. Dấu — là chưa có kết quả phù hợp. Điểm đã điền là **kế thừa** từ trace cũ. Chưa có lượt chạy mới với v1. API-Bank và ToolSandbox dùng End Task Pass, τ² dùng reward native. Single trên API-Bank dùng 30 bước. Hai cột ToolSandbox có phần trùng nhau, chỉ tính phí một lần.

| Phương pháp | Decision model | API-Bank 242 | ToolSandbox test 73 | ToolSandbox 129 | τ² 200 |
|---|---|---:|---:|---:|---:|
| Single | · | 141/242 (58.26%) | 47/73 (64.38%) | 76/129 (58.91%) | 142/200 (71.00%) |
| Fixed | · | 158/242 (65.29%) | — | — | — |
| Random | · | — | — | — | — |
| Magentic-One | · | — | 47/73 (64.38%) | 79/129 (61.24%) | — |
| SkillOrchestra | · | — | 48/73 (65.75%) | Không áp dụng | — |
| routing_only | Jev 1.14 | 166/242 (68.60%) | 48/73 (65.75%) | 78/129 (60.47%) | — |
| routing_only | Nemotron | — | 50/73 (68.49%) | 80/129 (62.02%) | — |
| routing_only | DeepSeek | — | — | — | — |
| routing_only | Gemini Decisions | — | 48/73 (65.75%) | 81/129 (62.79%) | — |
| litemas | Jev 1.14 | 177/242 (73.14%) | — | — | — |
| litemas | Nemotron | — | — | — | — |
| litemas | DeepSeek | — | — | — | — |
| litemas | Gemini Decisions | — | — | — | — |
| litemas_progress | Jev 1.14 | — | — | — | — |
| litemas_progress | Nemotron | — | — | — | — |
| litemas_progress | DeepSeek | — | — | — | — |
| litemas_progress | Gemini Decisions | — | — | — | — |

## Ngân sách inference một lượt, USD

| Benchmark | Ô kế thừa | Lượt còn lại | API | GPU | Cần thêm | Dự phòng +30% | Chỉ 12 cấu hình decision | Chạy mới toàn bộ |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| API-Bank | 4/17 | 3146 | 24.43 | 0.00 | 24.43 | 31.76 | 9.26 | 25.79 |
| ToolSandbox | 6/17 | 1419 | 5.76 | 0.00 | 5.76 | 7.49 | 5.27 | 13.90 |
| τ²-Bench | 1/17 | 3200 | 30.84 | 21.60 | 52.44 | 68.18 | 33.53 | 54.21 |
| Tổng | 11/51 | 7765 | 61.04 | 21.60 | 82.64 | 107.43 | 48.06 | 93.90 |

Cột chỉ 12 cấu hình tính phần còn thiếu của ba workflow × bốn model, đã gồm GPU. Chạy mới toàn bộ cũng giả định đã có handbook. Các số được làm tròn sau khi cộng. Đây là dự toán theo trace, chưa gồm fit, công cụ ngoài và phát sinh. Xem [giả định và giới hạn](../../docs/LITEMAS_TEAM_VI.md) trước khi đặt hạn mức.

Nếu chạy mới cả 36 ô decision để cùng thời điểm và cùng phiên bản, phí dự kiến là **50.00 USD**. Nếu giữ các baseline đã có và bổ sung mọi baseline còn thiếu, tổng này thành **84.58 USD**.

## Chỉ tham khảo

| Benchmark | Cấu hình | Kết quả | API đã ghi nhận (USD) |
|---|---|---:|---:|
| API-Bank | Single 10  | 138/242 (57.02%) | 0.07703 |
| ToolSandbox | routing_only DeepSeek 1017 | 82/129 (63.57%) | 0.29773 |
| ToolSandbox | routing_only DeepSeek 1017 | 48/73 (65.75%) | 0.14972 |
| ToolSandbox | SkillOrchestra  | 8/13 (61.54%) | 0.24683 |
| ToolSandbox | SkillOrchestra  | 56/86 (65.12%) | 1.44411 |
| τ²-Bench | litemas Jev 1.13 | 156/200 (78.00%) | 0.93378 |

Single 10 là đối chứng ngân sách. DeepSeek 1017 có giới hạn đầu ra riêng. SkillOrchestra 13 là validation và 86 là validation cộng test. Jev 1.13 khác checkpoint. Không cộng các tập con vào tổng. Không dùng coverage Train-100 làm ETP.

Tệp tạo bằng [build_experiment_matrix.py](../../scripts/build_experiment_matrix.py). Ghi kết quả mới ở thư mục riêng để bảo toàn bản kiểm kê này.
