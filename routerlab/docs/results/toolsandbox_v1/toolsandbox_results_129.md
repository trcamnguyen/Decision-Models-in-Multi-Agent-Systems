# Kết quả ToolSandbox trên 129 task

End-task Pass v1 (ETP) là chỉ số chính. Tất cả 14 phương pháp dùng cùng 129 task, seed 42. Similarity và milestone similarity lấy từ evaluator gốc. [Rubric](../../TOOL_SANDBOX_END_TASK_PASS_RUBRIC_V1_VI.md)

| Phương pháp | ETP | Thay đổi trạng thái | Tra cứu | Thiếu thông tin | Similarity | Milestone similarity | Similarity = 1 | Milestone similarity = 1 | Executor TB | Tool call TB | Token executor / router | USD | Giây/task |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Single agent | 60/129 (46,5%) | 28/51 | 28/50 | 4/28 | 0,6583 | 0,8134 | 21 | 41 | 2,05 | 11,02 | 4,943M / — | 0,4324 | ≈ 45,6 |
| Gemini 3.8 Flash | 72/129 (55,8%) | 32/51 | 35/50 | 5/28 | 0,6663 | 0,8214 | 20 | 40 | 3,47 | 5,43 | 2,263M / 0,843M | 1,1002 | 39,78 |
| DeepSeek | 71/129 (55,0%) | 34/51 | 36/50 | 1/28 | 0,6776 | 0,8482 | 20 | 42 | 4,57 | 5,37 | 2,481M / 1,322M | 0,4858 | ≈ 56,6 |
| Gemini Decision 1 | 70/129 (54,3%) | 35/51 | 34/50 | 1/28 | 0,6785 | 0,8413 | 24 | 45 | 3,71 | 6,13 | 2,930M / 1,121M | 0,4427 | ≈ 47,6 |
| PPLX Decider V1.3 27B | 61/129 (47,3%) | 34/51 | 26/50 | 1/28 | 0,6200 | 0,7905 | 19 | 41 | 3,56 | 5,10 | 2,188M / 1,040M | 0,1922 | ≈ 30,1 |
| Baseten Mammoth 1 | 61/129 (47,3%) | 33/51 | 26/50 | 2/28 | 0,6162 | 0,7790 | 20 | 41 | 3,67 | 5,27 | 2,178M / 1,062M | 0,2986 | 28,37 |
| GPT-6 Luna (JSON) | 60/129 (46,5%) | 29/51 | 28/50 | 3/28 | 0,6449 | 0,8077 | 22 | 43 | 5,05 | 6,65 | 3,025M / 1,096M | 0,4359 | 52,55 (*) |
| Jev 1.14 | 59/129 (45,7%) | 32/51 | 27/50 | 0/28 | 0,6373 | 0,7691 | 22 | 39 | 6,13 | 6,05 | 3,063M / 2,213M | 0,3753 | ≈ 40,1 |
| Qwen4 35B A3B | 59/129 (45,7%) | 30/51 | 27/50 | 2/28 | 0,6217 | 0,7923 | 19 | 41 | 4,07 | 5,57 | 2,383M / 1,003M | 0,3196 | 39,00 |
| Clef 2 | 58/129 (45,0%) | 27/51 | 29/50 | 2/28 | 0,5672 | 0,7454 | 16 | 39 | 3,98 | 4,98 | 2,371M / 1,168M | 0,4907 | ≈ 28,2 |
| Liquid d1.3 Ultra | 55/129 (42,6%) | 34/51 | 19/50 | 2/28 | 0,5967 | 0,7518 | 23 | 43 | 3,55 | 4,89 | 2,027M / 1,100M | 0,2261 | 29,55 |
| GPT-6 Luna Decisions | 55/129 (42,6%) | 30/51 | 24/50 | 1/28 | 0,5934 | 0,7639 | 18 | 40 | 5,60 | 6,88 | 3,208M / 1,444M | 0,4373 | ≈ 102,9 |
| Jev 1.13 | 52/129 (40,3%) | 27/51 | 25/50 | 0/28 | 0,6096 | 0,7337 | 20 | 36 | 7,37 | 6,19 | 3,557M / 2,603M | 0,4525 | ≈ 58,1 |
| Drex v1.5 | 49/129 (38,0%) | 29/51 | 20/50 | 0/28 | 0,5831 | 0,7149 | 23 | 40 | 6,50 | 6,03 | 3,072M / 1,775M | 0,3357 | ≈ 44,9 |

- Rubric v1 được chốt hậu nghiệm đối với bộ 129 task. Lần rà soát v1 đổi một nhãn PPLX từ pass sang fail vì truy vấn có bộ lọc chưa chứng minh được danh bạ trống. [Audit theo task](toolsandbox_results_129_audit.json)
- Dấu ≈ chỉ thời gian ước tính từ mốc tạo thư mục và ghi file. Dấu (*) chỉ trung bình GPT-6 Luna (JSON) trên 127 task sau khi bỏ hai task có retry khỏi riêng phép tính thời gian.
- Token trong bảng gồm executor và router của trace được lưu. Kiểm định tài nguyên tính tổng token ghi nhận được của executor, router và user simulator. Chi phí có tính phần user simulator ghi nhận được và chưa gồm RapidAPI.
