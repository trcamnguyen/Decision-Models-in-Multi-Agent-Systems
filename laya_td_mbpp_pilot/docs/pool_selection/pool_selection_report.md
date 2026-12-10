# Báo cáo chọn agent pool – trục MBPP+ (chỉ dev)

> Theo `pool-selection-criteria.md` v0.5 và `pool-selection-task.md` v1.1 · nhánh `pool_selection` · ngày 2026-12-10.
> Mọi số liệu dưới đây tính trên **100 bài dev** (n = 100). **Không có số liệu test.** Trạng thái: **chờ duyệt, chưa đóng băng.**

## 1. Thiết lập

Có 6 ứng viên. Mỗi ứng viên được chạy 1 lần trên 378 bài MBPP+ v0.2.0, sinh greedy với seed 2026, bf16, vLLM 0.21.0, trên L4. Chấm điểm bằng EvalPlus 0.3.1 trên Modal CPU. Dev/test chia 100/277 trên 377 bài; `Mbpp/793` bị loại vì không có test Plus. Nhiễu đo bằng cách chạy lại W_B trên 100 bài dev theo thứ tự xáo trộn: **ε = 0**. Ở mức ký tự có 4/100 output khác lần đầu, nhưng `pass_plus` không đổi ở bài nào. Vì ε = 0 nên ε/n = 0. Code: `experiments/pool_selection/select_pool.py`. Kết quả: `results/selection.json` và `results/combos.csv`. Chạy lại cho kết quả giống hệt.

## 2. Từng worker trên dev (M1, M8, M11)

| Worker | Backbone · chiến lược | size_b | acc plus | acc base | c_w (M8) | extraction_failed | bị cắt |
|---|---|---|---|---|---|---|---|
| W_A | Qwen2.5-Coder-1.5B · direct | 1.5 | 0.60 | 0.69 | 20 516 | 0 | 0 |
| W_B | Qwen2.5-Coder-7B · direct | 7 | **0.71** | 0.85 | 113 750 | 0 | 0 |
| W_C | Qwen2.5-Coder-7B · plan | 7 | 0.69 | 0.83 | 209 566 | 0 | 0 |
| W_D | Qwen2.5-7B · plan | 7 | 0.64 | 0.81 | 189 581 | 0 | 0 |
| W_E | DeepSeek-Coder-6.7B · direct | 6.7 | 0.67 | 0.75 | 110 470 | 0 | 0 |
| W_F | Llama-3.1-8B · direct | 8 | 0.59 | 0.69 | 127 720 | 0 | 0 |

Kết quả trên cả 378 bài:
- **Bước 1:** tỉ lệ `extraction_failed` cao nhất là 0,3% (W_A), dưới ngưỡng 10%, nên không phải chạy lại ứng viên nào.
- Tỉ lệ bị cắt ở `max_new_tokens` cao nhất là 0,3%, dưới ngưỡng 5%.
- Không có lần thử lại nào do hạ tầng.

## 3. Chọn pool (bước 2–4)

- **Bước 2 (M6):** không worker nào bị trội, nên còn đủ 6 worker và **35 tổ hợp**.
- **Bước 3–4:** 19/35 tổ hợp thỏa cả C1, C2 và C3. Mọi tổ hợp thỏa C3 đều chứa W_A, vì W_A là worker duy nhất có size_b ≤ 3.

**Top 10 tổ hợp theo Gap.** CI là khoảng tin cậy 95%, tính bằng bootstrap 10 000 lần, seed 2026. `p` là M7, "tiết kiệm" là M10, M9 là chi phí oracle-rẻ-nhất.

| # | Tổ hợp | BSW | Oracle | Gap | CI 95% | p | tiết kiệm | M9 | C1 | C2 | C3 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | **A+D+E+F** | E 0.67 | 0.79 | **0.12** | [0.06, 0.17] | 0.81 | 0.62 | 42 015 | ✓ | ✓ | ✓ |
| 2 | C+D+E+F | C 0.69 | 0.80 | 0.11 | [0.05, 0.16] | 0.87 | 0.43 | 118 891 | ✓ | ✓ | ✗ |
| 3 | A+D+E | E 0.67 | 0.78 | 0.11 | [0.05, 0.16] | 0.81 | 0.63 | 41 081 | ✓ | ✓ | ✓ |
| 4 | A+B+D+E | B 0.71 | 0.82 | 0.11 | [0.05, 0.16] | 0.76 | 0.62 | 42 674 | ✓ | ✓ | ✓ |
| 5 | B+D+E+F | B 0.71 | 0.82 | 0.11 | [0.05, 0.16] | 0.85 | 0.04 | 108 635 | ✓ | ✓ | ✗ |
| 6 | B+C+E+F | B 0.71 | 0.82 | 0.11 | [0.05, 0.16] | 0.85 | 0.04 | 108 831 | ✓ | ✓ | ✗ |
| 7 | A+B+E+F | B 0.71 | 0.81 | 0.10 | [0.05, 0.15] | 0.76 | 0.64 | 40 586 | ✓ | ✓ | ✓ |
| 8 | A+B+C+E | B 0.71 | 0.81 | 0.10 | [0.04, 0.14] | 0.76 | 0.64 | 41 062 | ✓ | ✓ | ✓ |
| 9 | A+C+D+E | C 0.69 | 0.79 | 0.10 | [0.04, 0.14] | 0.81 | 0.79 | 43 120 | ✓ | ✓ | ✓ |
| 10 | B+C+D+E | B 0.71 | 0.81 | 0.10 | [0.04, 0.15] | 0.85 | 0.04 | 109 024 | ✓ | ✓ | ✗ |

**Đề xuất: pool {W_A, W_D, W_E, W_F}.**

**Lý do, đối chiếu từng tiêu chí:**
- **C1:** Gap = 0,12 ≥ 0,05, và cận dưới CI = 0,06 > ε/n = 0.
- **C2:** cả 4 worker đều thỏa nhánh (i), số bài chỉ-mình-nó-giải là A = 2, D = 5, E = 5, F = 1, đều lớn hơn ε = 0. Ngoài ra, worker rẻ nhất W_A còn có p = 0,81.
- **C3:** W_A có 1,5B (≤ 3B); W_D và W_F có ≥ 7B.
- **C4:** pool có 4 worker.
- **Bước 4:** đây là tổ hợp có gap lớn nhất, không có tổ hợp nào hòa, nên không cần tới luật phá hòa bằng M9.

Tiềm năng tiết kiệm của oracle-rẻ-nhất so với luôn dùng BSW là **62%** (M10).

## 4. C5, độ nhạy, cặp đối chứng

**C5 (M12):** router kNN với k = 5, embedding bge-small-en-v1.5 chạy trên CPU, leave-one-out trên dev. Với pool đề xuất, kNN đạt **0,64**, so với BSW 0,67, Random 0,625 và Oracle 0,79. kNN chọn W_A 45 lần, W_E 32 lần, W_D 22 lần, W_F 1 lần.
- kNN **không thắng BSW**. Theo tài liệu gốc, trường hợp này chưa đủ để kết luận gì.
- C5 chỉ để báo cáo, không dùng để loại tổ hợp.

**Độ nhạy ngưỡng:** thử ngưỡng gap của C1 ở 0,03 / 0,05 / 0,07 và ngưỡng p của C2(ii) ở 30% / 50% / 70%. Cả 9 tổ hợp ngưỡng **đều chọn A+D+E+F**. Số tổ hợp đủ điều kiện là 19 khi ngưỡng gap bằng 0,03 hoặc 0,05, và 17 khi bằng 0,07.

**Cặp đối chứng (M13),** đếm số bài chỉ một bên giải được:

| Cặp | Trục | chỉ bên trái | chỉ bên phải |
|---|---|---|---|
| A ↔ B | kích thước | 6 | 17 |
| B ↔ C | chiến lược | 6 | 4 |
| C ↔ D | chuyên môn | 8 | 3 |
| B ↔ E | họ model | 11 | 7 |
| D ↔ F | họ model | 12 | 7 |

Hai trục tạo bù trừ hai chiều mạnh nhất là **họ model** (B↔E: 11 so với 7) và **kích thước** (17 so với 6). Trục chiến lược tạo bù trừ ít nhất (6 so với 4).

## 5. Điểm cần người duyệt lưu ý

1. **Pool đề xuất thắng sát nút.** Pool A+D+E+F hơn các tổ hợp đứng sau đúng **1 bài** (gap 0,12 so với 0,11). Pool này không chứa W_B, worker tốt nhất trên dev. A+B+D+E có gap 0,11, nhưng BSW (0,71) và Oracle (0,82) đều cao hơn. Vì ε = 0, luật hòa "chênh lệch gap ≤ ε/n" không gom được hai tổ hợp này vào một nhóm hòa. Do winner's curse, gap trên test dự kiến sẽ thấp hơn trên dev.
2. **ε = 0 làm C2(i) lỏng:** chỉ cần 1 bài chỉ-mình-nó-giải là đạt, như W_F với 1 bài. Tôi vẫn áp dụng đúng tiêu chí đã chốt.
3. **Cách hiểu M9:** "worker rẻ nhất trong số worker giải được" được tính theo **c(w,t) thực tế của từng bài**. Nếu không ai giải được, lấy worker có size_b nhỏ nhất. Trong lần chọn này M9 không được dùng, vì không có hòa.

## 6. Chi phí Modal thực tế (M14) – tổng ≈ $0.99, trần $10

| Backbone (ma trận chính) | Nạp model (s) | Sinh (s) | USD |
|---|---|---|---|
| Qwen2.5-Coder-1.5B | 221 | 29 | 0.052 |
| Qwen2.5-Coder-7B (W_B, W_C, W_B chạy lại) | 360 | 207 | 0.117 |
| Qwen2.5-7B | 256 | 98 | 0.073 |
| DeepSeek-Coder-6.7B | 473 | 70 | 0.112 |
| Llama-3.1-8B | 664 | 55 | 0.148 |

| Hạng mục | USD |
|---|---|
| GPU, ma trận chính | 0.50 |
| GPU, smoke test (gồm lần giả lập ngắt và lần chạy lại W_E) | 0.38 |
| GPU, các lần khởi động lỗi (ước tính) | 0.05 |
| CPU: tải trọng số, kiểm tra, chấm điểm | 0.06 |

Đơn giá L4 là $0.000206/giây. Phần nạp model gồm cả thời gian container khởi động.

## 7. Sai lệch so với kế hoạch

- **Đã được duyệt trước:**
  - Bỏ `Mbpp/793` khỏi phép chia, nên chia 100/277.
  - Chấm điểm trên Modal CPU.
  - Thêm hàm mới `extract_last_python_block`.
- **Hạ tầng (đã được duyệt):** với transformers 5, tokenizer DeepSeek bị nạp thành `LlamaTokenizer`. Hậu quả là prompt lẫn output đều sai và smoke test bị `extraction_failed` 5/5. Cách sửa: dựng tokenizer từ chính `tokenizer.json` gốc. Mọi backbone giờ đều phải qua bước kiểm tra mã hóa–giải mã lại trước khi sinh. Log hỏng được giữ ở `smoke/invalid/`.
- **Lỗi khởi động đã sửa, không ảnh hưởng dữ liệu:**
  - Container crash do đường dẫn sai trong code (2 job đầu).
  - EvalPlus nạp nhầm toàn bộ dataset vì import trước khi đặt biến môi trường.
  - Thiếu revision của tokenizer khi chạy offline (2 lần, mỗi lần 3 lần thử).
- Smoke test dùng lô 2 bài để kiểm tra việc ghi theo lô; ma trận chính dùng lô 100 bài.
- **Chưa điền "Ngày chốt"** trong `pool-selection-criteria.md`. File nhiệm vụ yêu cầu điền trước Giai đoạn 3; người dùng cần bổ sung.
- Ngưỡng `p ≥ 50%` của C2(ii) vẫn đang chờ chốt. Ngưỡng này không ảnh hưởng tới pool được chọn: cả 4 worker đều thỏa C2 theo nhánh (i), và cả 9 tổ hợp ngưỡng đều chọn cùng một pool.
