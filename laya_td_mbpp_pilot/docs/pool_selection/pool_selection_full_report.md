# Báo cáo tổng hợp – chọn agent pool cho trục MBPP+

> Nhánh `pool_selection` · ngày 2026-12-10 · theo `pool-selection-criteria.md` v0.6 (Ngày chốt 2026-12-09) và `pool-selection-task.md` v1.2.
> Báo cáo này gom toàn bộ kết quả đã chạy ở Giai đoạn 0–6. Báo cáo chọn pool gốc (chỉ dev, viết trước khi xem test) vẫn giữ ở `pool_selection_report.md`.

## Tóm tắt

- Chạy 6 ứng viên worker trên đủ 378 bài MBPP+ v0.2.0, cộng một lần chạy lại W_B để đo nhiễu (ε = 0).
- Pool được chọn trên 100 bài dev theo tiêu chí đã chốt và được người dùng duyệt: **{W_A, W_D, W_E, W_F}**.
- Gap Oracle − BSW: **0,120 trên dev**, **0,116 trên test** (CI 95% [0,079; 0,155]). Tiêu chí C1 đạt trên cả hai tập.
- W_B (không nằm trong pool) là worker đơn lẻ tốt nhất trên test (0,747), cao hơn BSW của pool (0,718).
- Tổng chi phí Modal ≈ **$0,99** trên trần $10.

## 1. Thiết lập

| Hạng mục | Giá trị |
|---|---|
| Dataset | EvalPlus MBPP+ v0.2.0, 378 bài; sinh và ghi log đủ 378 bài |
| Chia dev/test | 100 / 277 trên 377 bài, seed 2026; `Mbpp/793` bị loại vì có 0 test Plus |
| Tiêu chí pass | `pass_plus` (ghi kèm `pass_base`); time limit = max(1 s, 4 × thời gian lời giải tham chiếu) |
| Sinh code | vLLM 0.21.0 offline, L4, bf16, greedy (temperature 0), seed 2026, `max_model_len` 4096, lô 100 bài; revision HF của cả 5 backbone được ghim |
| Prompt | system "You are a Python programmer."; `mbpp_direct_v1` (512 token ra), `mbpp_plan_v1` (1024 token ra) |
| Trích xuất code | khối ```` ```python ```` cuối cùng (`extract_last_python_block`); không có → `extraction_failed`, tính là fail |
| Chấm điểm | EvalPlus 0.3.1 trên Modal CPU, cùng một image cho mọi ứng viên |
| Chi phí worker `c_w` | `size_b × (prompt_tokens + completion_tokens)` |
| Bootstrap | 10 000 lần, seed 2026, dùng chung chỉ số cho mọi tổ hợp |

**Ứng viên:**

| Worker | Backbone | size_b | Chiến lược |
|---|---|---|---|
| W_A | Qwen2.5-Coder-1.5B-Instruct | 1.5 | direct |
| W_B | Qwen2.5-Coder-7B-Instruct | 7 | direct |
| W_C | Qwen2.5-Coder-7B-Instruct | 7 | plan |
| W_D | Qwen2.5-7B-Instruct | 7 | plan |
| W_E | deepseek-coder-6.7b-instruct | 6.7 | direct |
| W_F | Llama-3.1-8B-Instruct | 8 | direct |

## 2. Giai đoạn 1–2: chuẩn bị và smoke test

- `check_cards.py` đạt (P1–P4).
- Prompt dài nhất (token, có chat template): W_A/W_B 219, W_C/W_D 233, W_E 230, W_F 201 – đều xa giới hạn 4096. Mọi bài đều có ví dụ `assert`.
- Function chấm điểm CPU được kiểm tra bằng lời giải chuẩn của 5 bài: cả 5 pass base và plus.
- Smoke test chạy 5 bài dev cho mỗi ứng viên, có giả lập ngắt giữa chừng để kiểm tra việc chạy tiếp từ log.
- Smoke test phát hiện lỗi tokenizer DeepSeek dưới transformers 5 (W_E `extraction_failed` 5/5). Đã sửa bằng cách dựng tokenizer từ `tokenizer.json` gốc, thêm bước kiểm tra mã hóa–giải mã lại cho mọi backbone, rồi chạy lại smoke W_E. Log hỏng giữ ở `smoke/invalid/`.

## 3. Giai đoạn 3: ma trận ứng viên (378 bài)

| Worker | extraction_failed | bị cắt (`length`) | thử lại do hạ tầng |
|---|---|---|---|
| W_A | 0,26% (1 bài) | 0,26% (1 bài) | 0 |
| W_B, W_C, W_D, W_E, W_F, W_B chạy lại | 0% | 0% | 0 |

Không ứng viên nào vượt ngưỡng 10% (`extraction_failed`) hay 5% (bị cắt). Đầu ra: `main/raw/*.jsonl`, `matrix.csv`, `stage3_summary.json`.

**Nhiễu:** W_B chạy lại trên 100 bài dev với thứ tự xáo trộn (seed 2026). 4/100 output khác ở mức ký tự, nhưng không bài nào đổi `pass_plus` → **ε = 0**.

## 4. Độ chính xác từng worker

| Worker | dev plus | dev base | test plus | test base | c_w dev | token vào / ra (dev, TB) |
|---|---|---|---|---|---|---|
| W_A | 0,60 | 0,69 | 0,614 | 0,693 | 20 516 | 100 / 37 |
| W_B | **0,71** | **0,85** | **0,747** | **0,848** | 113 750 | 100 / 63 |
| W_C | 0,69 | 0,83 | 0,729 | 0,838 | 209 566 | 114 / 186 |
| W_D | 0,64 | 0,81 | 0,718 | 0,823 | 189 581 | 114 / 157 |
| W_E | 0,67 | 0,75 | 0,643 | 0,755 | 110 470 | 109 / 56 |
| W_F | 0,59 | 0,69 | 0,643 | 0,736 | 127 720 | 118 / 41 |

- Chiến lược plan (W_C, W_D) tốn gần gấp đôi W_B mà không chính xác hơn.
- Mỗi worker có 9–17 bài dev pass base nhưng trượt Plus (A 10, B 14, C 15, D 17, E 9, F 11).
- Thứ hạng thay đổi giữa dev và test: W_D từ hạng 4 lên hạng 3, W_E từ hạng 3 xuống đồng hạng 5.

**Số worker giải được mỗi bài (`pass_plus`):**

| Số worker | 0 | 1 | 2 | 3 | 4 | 5 | 6 |
|---|---|---|---|---|---|---|---|
| Dev (100 bài) | 17 | 8 | 7 | 5 | 3 | 19 | 41 |
| Test (277 bài) | 36 | 16 | 20 | 21 | 23 | 43 | 118 |

Oracle của cả 6 worker: 0,83 trên dev, 0,870 trên test.

**Giao số bài giải được trên dev, |S_u ∩ S_v|:**

| | A | B | C | D | E | F |
|---|---|---|---|---|---|---|
| A | 60 | 54 | 56 | 52 | 54 | 52 |
| B | 54 | 71 | 65 | 60 | 60 | 54 |
| C | 56 | 65 | 69 | 61 | 60 | 55 |
| D | 52 | 60 | 61 | 64 | 56 | 52 |
| E | 54 | 60 | 60 | 56 | 67 | 54 |
| F | 52 | 54 | 55 | 52 | 54 | 59 |

## 5. Giai đoạn 4–5: chọn pool (chỉ dev)

- **Bước 1:** mọi ứng viên đạt chất lượng đầu ra.
- **Bước 2 (M6):** không worker nào bị trội → 35 tổ hợp 3–4 worker.
- **Bước 3–4:** 19/35 tổ hợp thỏa C1, C2, C3. Mọi tổ hợp thỏa C3 đều chứa W_A (worker duy nhất ≤ 3B).

| # | Tổ hợp | BSW | Oracle | Gap | CI 95% | p (M7) | tiết kiệm (M10) | C1 | C2 | C3 |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | **A+D+E+F** | E 0,67 | 0,79 | **0,12** | [0,06; 0,17] | 0,81 | 62% | ✓ | ✓ | ✓ |
| 2 | C+D+E+F | C 0,69 | 0,80 | 0,11 | [0,05; 0,16] | 0,87 | 43% | ✓ | ✓ | ✗ |
| 3 | A+D+E | E 0,67 | 0,78 | 0,11 | [0,05; 0,16] | 0,81 | 63% | ✓ | ✓ | ✓ |
| 4 | A+B+D+E | B 0,71 | 0,82 | 0,11 | [0,05; 0,16] | 0,76 | 62% | ✓ | ✓ | ✓ |
| 5 | B+D+E+F | B 0,71 | 0,82 | 0,11 | [0,05; 0,16] | 0,85 | 4% | ✓ | ✓ | ✗ |
| 6 | B+C+E+F | B 0,71 | 0,82 | 0,11 | [0,05; 0,16] | 0,85 | 4% | ✓ | ✓ | ✗ |
| 7 | A+B+E+F | B 0,71 | 0,81 | 0,10 | [0,05; 0,15] | 0,76 | 64% | ✓ | ✓ | ✓ |
| 8 | A+B+C+E | B 0,71 | 0,81 | 0,10 | [0,04; 0,14] | 0,76 | 64% | ✓ | ✓ | ✓ |
| 9 | A+C+D+E | C 0,69 | 0,79 | 0,10 | [0,04; 0,14] | 0,81 | 79% | ✓ | ✓ | ✓ |
| 10 | B+C+D+E | B 0,71 | 0,81 | 0,10 | [0,04; 0,15] | 0,85 | 4% | ✓ | ✓ | ✗ |

**Pool được chọn: {W_A, W_D, W_E, W_F}.**
- C1: gap 0,12 ≥ 0,05; cận dưới CI 0,06 > ε/n = 0.
- C2: cả 4 worker thỏa nhánh (i), bài chỉ-mình-nó-giải A 2, D 5, E 5, F 1 (> ε = 0).
- C3: W_A 1,5B; W_D và W_F ≥ 7B. C4: 4 worker.
- Bước 4: gap lớn nhất, không hòa, không cần phá hòa bằng M9 (42 015).

**C5 – router kNN** (k = 5, bge-small-en-v1.5, leave-one-out trên dev): 0,64, so với BSW 0,67, Random 0,625, Oracle 0,79. kNN chọn W_A 45, W_E 32, W_D 22, W_F 1 lần. Không thắng BSW → chưa kết luận được.

**Độ nhạy:** cả 9 tổ hợp ngưỡng (gap 0,03/0,05/0,07 × p 30/50/70%) đều chọn A+D+E+F.

**Cặp đối chứng (M13, dev):**

| Cặp | Trục | Chỉ bên trái | Chỉ bên phải |
|---|---|---|---|
| A ↔ B | kích thước | 6 | 17 |
| B ↔ C | chiến lược | 6 | 4 |
| C ↔ D | chuyên môn | 8 | 3 |
| B ↔ E | họ model | 11 | 7 |
| D ↔ F | họ model | 12 | 7 |

Họ model và kích thước tạo bù trừ nhiều nhất; chiến lược tạo ít nhất.

## 6. Quyết định và đóng băng

| Quyết định | Giá trị |
|---|---|
| Ngày chốt tiêu chí | 2026-12-09 |
| Ngưỡng C2(ii) | `p ≥ 50%` |
| Pool | {W_A, W_D, W_E, W_F}, duyệt 2026-12-10 |
| Đóng băng | `experiments/pool_selection/pool_frozen.yaml`, commit chọn pool `e3e376c` |
| GVHD duyệt | chưa |

Những lưu ý đã được chấp nhận khi duyệt: pool thắng sát nút (hơn hạng 2 đúng 1 bài), không chứa W_B; ε = 0 làm C2(i) lỏng (W_F được giữ nhờ 1 bài).

## 7. Giai đoạn 6: kết quả trên test (n = 277)

| | Dev (n = 100) | Test (n = 277) |
|---|---|---|
| BSW của pool | W_E 0,670 | **W_D 0,718** |
| Oracle của pool | 0,790 | **0,834** |
| **Gap** | **0,120** | **0,116** |
| CI 95% của gap | [0,06; 0,17] | [0,079; 0,155] |
| Random | 0,625 | 0,654 |
| Oracle − W_E (BSW chọn trên dev) | 0,120 | 0,191 |
| Bài chỉ-mình-nó-giải (A / D / E / F) | 2 / 5 / 5 / 1 | 3 / 17 / 7 / 2 |

- C1 vẫn đạt trên test; mọi worker trong pool vẫn có bài chỉ-mình-nó-giải.
- **Winner's curse nhỏ:** gap chỉ giảm 0,004.
- **Thứ hạng worker không ổn định:** BSW đổi từ W_E sang W_D (trên test W_D giải hơn W_E 21 bài).
- **Mốc so sánh cho orchestrator:** W_B đơn lẻ đạt 0,747 trên test, cao hơn BSW của pool 0,029. Oracle của pool hơn W_B 0,087. Orchestrator nên được so với cả BSW của pool (0,718) và "luôn gọi W_B" (0,747).
- Không so sánh các tổ hợp khác trên test và không đổi pool theo số liệu test.

## 8. Chi phí Modal (tổng ≈ $0,99, trần $10)

| Hạng mục | USD |
|---|---|
| GPU, ma trận chính (5 backbone) | 0,50 |
| GPU, smoke test (gồm giả lập ngắt và chạy lại W_E) | 0,38 |
| GPU, khởi động lỗi (ước tính) | 0,05 |
| CPU: tải trọng số, kiểm tra prompt, chấm điểm | 0,06 |

| Backbone (ma trận chính) | Nạp model (s) | Sinh (s) | USD |
|---|---|---|---|
| Qwen2.5-Coder-1.5B | 221 | 29 | 0,052 |
| Qwen2.5-Coder-7B (W_B, W_C, W_B chạy lại) | 360 | 207 | 0,117 |
| Qwen2.5-7B | 256 | 98 | 0,073 |
| DeepSeek-Coder-6.7B | 473 | 70 | 0,112 |
| Llama-3.1-8B | 664 | 55 | 0,148 |

Phần lớn thời gian GPU là nạp model. Chấm điểm toàn bộ ma trận mất ≈ 2 693 CPU-giây. Đơn giá L4 $0,000206/giây. Sau khi chạy xong, không còn app nào của thí nghiệm đang chạy.

## 9. Sự cố và sai lệch so với kế hoạch

- **Đã duyệt trước:** bỏ `Mbpp/793` (dev/test 100/277); chấm điểm trên Modal CPU; hàm mới `extract_last_python_block`; vLLM 0.21.0 với revision ghim.
- **Tokenizer DeepSeek** (đã duyệt): transformers 5 nạp nhầm thành `LlamaTokenizer`; sửa bằng `PreTrainedTokenizerFast` từ `tokenizer.json` gốc + kiểm tra mã hóa–giải mã lại.
- **Lỗi khởi động, không ảnh hưởng dữ liệu:** container crash do đường dẫn (2 job đầu, gây email cảnh báo của Modal); EvalPlus import trước khi đặt biến môi trường dataset; container chấm điểm dùng lại gây lỗi file (sửa bằng subprocess mỗi lô); thiếu revision tokenizer khi chạy offline.
- **Ngày chốt** được điền sau khi chạy ma trận; các thay đổi tiêu chí v0.3–v0.6 đều ghi trong lịch sử thay đổi và không dựa trên kết quả dev.

## 10. Tái lập

| Bước | Lệnh / file |
|---|---|
| Chia dev/test | `experiments/pool_selection/make_split.py` → `split.json` |
| Sinh code | `modal run modal_pool.py::generate --tag main` → Volume `kltn-pool-selection-runs` |
| Chấm điểm | `modal run modal_pool.py::score --tag main` → `main/raw/*.jsonl` |
| Ma trận | `build_matrix.py` → `matrix.csv`, `stage3_summary.json` |
| Chọn pool | `select_pool.py` → `results/combos.csv`, `results/selection.json` (chạy lại cho kết quả giống hệt) |
| Đánh giá test | `evaluate_pool_on_test.py` (cần `pool_frozen.yaml`) → `results/test_eval.json` |
| Chi phí | `cost_log.json` |
