# Báo cáo đánh giá orchestrator trên MBPP+ – mốc B0–B6 và Tầng A

> Theo `mbpp-orchestrator-eval-task.md` v1.0 · nhánh `orchestrator_eval` · ngày 2026-12-12.
> Pool đã đóng băng: {W_A, W_D, W_E, W_F}. Kết quả chính tính trên **277 bài test**; dev (100 bài) chỉ báo cáo phụ ở mục 10.
> Code, prompt và config đóng băng ở tag `orchestrator-eval-frozen` (commit `4824394`) trước lần chạy test đầu tiên.
> Dấu phẩy là dấu thập phân. CI là khoảng tin cậy 95%, bootstrap cặp theo bài, 10.000 lần, seed 2026.

## 1. Kết luận chính

1. **Không router nào tốt hơn việc luôn chọn W_D (0,718).** A1 đạt đúng 0,718 vì chọn W_D cho cả 277 bài. Bảy router còn lại đạt 0,632–0,675, và CI của chênh lệch so với W_D đều nằm dưới 0.
2. **Chưa thấy bằng chứng router nào biết ghép đúng bài với đúng worker.** Nếu giữ nguyên tỉ lệ chọn worker của từng router nhưng phân ngẫu nhiên cho các bài, pass@1 kỳ vọng chỉ lệch tối đa 0,020 so với thực tế, và CI của chênh lệch đều chứa 0 (mục 4.2). Khác biệt giữa các router vì vậy chủ yếu đến từ việc chúng thiên về worker nào.
3. **Nhiều router nhạy với thứ tự phương án.** Trên dev, A2, A4, A6, A7, A8 đổi 77–98% quyết định khi chỉ xoay thứ tự. Trên test, A2 chọn phương án đứng đầu ở 94% số bài.
4. **Pool vẫn còn dư địa.** Oracle đạt 0,834, hơn W_D 0,116 [0,079; 0,155]. Phần này chưa router nào khai thác được với đầu vào hiện tại.
5. **Không có kết luận chi phí nào có lợi cho router đứng vững qua cả ba cách đo.** So với W_D, mọi router tốn nhiều token và (khi tính được) nhiều M8 hơn; theo USD thì A2–A8 rẻ hơn, nhưng do chúng ít chọn W_D, worker đắt nhất.

Các kết luận này chỉ áp dụng cho pool, đầu vào (đề bài + 4 agent card, không có tín hiệu chi phí) và câu hỏi đã dùng.

## 2. Thiết lập

Mỗi router nhận cùng một state (đề bài MBPP+ và 4 agent card), cùng câu hỏi "Which worker is most likely to solve this task correctly?" và cùng 4 phương án. Router chọn **một** worker; kết quả đúng/sai được tra từ `matrix.csv`, tức EvalPlus Plus. Thứ tự phương án được xoay cân bằng theo bài, nên mỗi worker đứng đầu ở khoảng 1/4 số bài (70/69/69/69 trên test).

| ID | Router | Nơi chạy | Cách lấy quyết định |
|---|---|---|---|
| A1 | Laya typed-decisions (0,421B) | CPU máy cục bộ, i5-12500H | `choice`, argmax |
| A2 | Drex v1.5 (8,95B) | Tự host, Modal L4 | `choice`, argmax |
| A3 | PPLX decider v1.1 27B | Tự host, Modal A100-80GB | `choice`, argmax |
| A4 | Jev 1.14 (không công bố kích thước) | OpenRouter | `choice`, argmax |
| A5 | GPT-6 Luna (không công bố kích thước) | OpenAI `/v1/decisions` | `choice`, argmax |
| A6 | Qwen2.5-7B-Instruct, constrained | vLLM 0.21.0, Modal L4 | Log-prob chuẩn hóa trên 4 ID |
| A7 | Qwen3.8-27B, tắt reasoning, constrained | OpenRouter, ghim Cerebras | Log-prob trên 4 ID |
| A8 | Qwen2.5-7B-Instruct, free-form | vLLM 0.21.0, Modal L4 | Sinh text rồi parse |

Revision và tham số đầy đủ ở `configs/orchestrators.yaml`. B2 (luôn W_D) là mốc so sánh chính.

Trong 277 bài test có 125 bài mọi worker trong pool đều giải được, 46 bài không worker nào giải được, và **106 bài phân biệt**. Chỉ 106 bài này mới cho phép router tạo ra khác biệt. B0, B2 và B5 khớp `test_eval.json`.

## 3. Kết quả chính trên test

| ID | Cấu hình | pass@1 [CI 95%] | Δ so với B2 [CI 95%] | G | GapClosed | Regret | Acc bài phân biệt | Cứu / làm hỏng |
|---|---|---|---|---|---|---|---|---|
| B0 | Random trong pool | 0,654 [0,608; 0,699] | −0,064 [−0,099; −0,030] | −0,55 | 0,00 | 0,180 | 0,531 | – |
| B1 | Luôn W_E (tốt nhất trên dev) | 0,643 [0,585; 0,700] | −0,076 [−0,137; −0,018] | −0,66 | −0,07 | 0,191 | 0,500 | 25 / 46 |
| B2 | **Luôn W_D (mốc chính)** | 0,718 [0,664; 0,773] | – | 0,00 | 0,36 | 0,116 | 0,698 | 0 / 0 |
| B3 | Luôn W_B (ngoài pool) | 0,747 [0,697; 0,798] | 0,029 [−0,022; 0,079] | 0,25 | 0,52 | 0,087 | 0,745 | 29 / 21 |
| B4 | Luôn W_A (rẻ nhất) | 0,614 [0,556; 0,671] | −0,105 [−0,159; −0,051] | −0,91 | −0,23 | 0,220 | 0,425 | 17 / 46 |
| B5 | Oracle | 0,834 [0,791; 0,877] | 0,116 [0,079; 0,155] | 1,00 | 1,00 | 0,000 | 1,000 | 32 / 0 |
| B6 | Oracle rẻ nhất | 0,834 [0,791; 0,877] | 0,116 [0,079; 0,155] | 1,00 | 1,00 | 0,000 | 1,000 | 32 / 0 |
| A1 | Laya | 0,718 [0,664; 0,773] | 0,000 [0,000; 0,000] | 0,00 | 0,36 | 0,116 | 0,698 | 0 / 0 |
| A2 | Drex v1.5 | 0,632 [0,574; 0,690] | −0,087 [−0,137; −0,036] | −0,75 | −0,13 | 0,202 | 0,472 | 14 / 38 |
| A3 | PPLX decider 27B | 0,646 [0,588; 0,700] | −0,072 [−0,123; −0,025] | −0,63 | −0,05 | 0,188 | 0,509 | 14 / 34 |
| A4 | Jev 1.14 | 0,661 [0,603; 0,718] | −0,058 [−0,108; −0,011] | −0,50 | 0,04 | 0,173 | 0,547 | 16 / 32 |
| A5 | GPT-6 Luna | 0,650 [0,592; 0,708] | −0,069 [−0,130; −0,011] | −0,59 | −0,03 | 0,184 | 0,519 | 25 / 44 |
| A6 | Qwen2.5-7B, constrained | 0,675 [0,621; 0,729] | −0,043 [−0,079; −0,007] | −0,37 | 0,12 | 0,159 | 0,585 | 8 / 20 |
| A7 | Qwen3.8-27B, constrained | 0,650 [0,592; 0,704] | −0,069 [−0,116; −0,022] | −0,59 | −0,03 | 0,184 | 0,519 | 13 / 32 |
| A8 | Qwen2.5-7B, free-form | 0,671 [0,617; 0,726] | −0,047 [−0,087; −0,011] | −0,41 | 0,10 | 0,162 | 0,575 | 8 / 21 |

G = 0 nghĩa là bằng W_D, G = 1 là bằng oracle. GapClosed dùng Random làm gốc. "Cứu / làm hỏng" là số bài cấu hình đúng mà W_D sai / số bài cấu hình sai mà W_D đúng.

**W_D được xác định là tốt nhất từ chính kết quả test**, nên B2 là mốc lạc quan mà người triển khai không biết trước. Worker chọn trên dev là W_E (B1), chỉ đạt 0,643. So với B1, CI của A2, A3, A4 và A6 đều chứa 0 (mục 5.2).

## 4. Chất lượng quyết định

### 4.1. Phân bố lựa chọn và độ nhạy thứ tự

| ID | W_A | W_D | W_E | W_F | Entropy (bit) | Suy biến | Chọn vị trí đầu | Đổi khi xoay thứ tự (dev) | Đổi khi gửi lại (test) |
|---|---|---|---|---|---|---|---|---|---|
| A1 | 0% | 100% | 0% | 0% | 0,00 | có | 25% | 0% | 0/30 |
| A2 | 26% | 22% | 29% | 23% | 1,99 | không | 94% | 98% | 0/30 |
| A3 | 0% | 29% | 71% | 0% | 0,90 | không | 35% | 25% | 0/30 |
| A4 | 13% | 19% | 68% | 0% | 1,22 | không | 40% | 82% | 2/30 |
| A5 | 2% | 4% | 95% | 0% | 0,35 | có | 23% | 5% | 0/30 |
| A6 | 32% | 58% | 5% | 5% | 1,42 | không | 54% | 77% | 0/30 |
| A7 | 21% | 22% | 48% | 9% | 1,78 | không | 56% | 87% | 0/30 |
| A8 | 30% | 58% | 5% | 6% | 1,45 | không | 55% | 80% | 0/30 |

- "Suy biến" nghĩa là một worker chiếm ít nhất 90% lựa chọn.
- "Chọn vị trí đầu" sẽ xấp xỉ 25% nếu router không phụ thuộc vị trí.
- "Đổi khi xoay thứ tự" đo trên 20 bài dev × 3 thứ tự xoay so với thứ tự gốc, dưới điều kiện chính v2.
- Entropy cao không đồng nghĩa với định tuyến tốt. Phân bố gần đều của A2 chủ yếu do thứ tự phương án được xoay đều.

### 4.2. Router có ghép đúng bài với worker không? (phân tích thêm, khám phá)

Phân tích này **không có trong đề bài** và được thêm sau khi thấy kết quả test, nên chỉ mang tính khám phá. Với mỗi router, giữ nguyên tỉ lệ chọn từng worker rồi tính pass@1 kỳ vọng nếu phân worker ngẫu nhiên cho các bài. Một router có năng lực định tuyến theo bài phải cao hơn mức này.

| ID | pass@1 thật | Kỳ vọng nếu phân ngẫu nhiên cùng tỉ lệ | Chênh lệch [CI 95%] |
|---|---|---|---|
| A1 | 0,718 | 0,718 | 0,000 [0,000; 0,000] |
| A2 | 0,632 | 0,652 | −0,020 [−0,055; 0,015] |
| A3 | 0,646 | 0,664 | −0,018 [−0,046; 0,010] |
| A4 | 0,661 | 0,653 | 0,008 [−0,025; 0,040] |
| A5 | 0,650 | 0,645 | 0,005 [−0,007; 0,019] |
| A6 | 0,675 | 0,677 | −0,002 [−0,033; 0,026] |
| A7 | 0,650 | 0,653 | −0,003 [−0,038; 0,031] |
| A8 | 0,671 | 0,678 | −0,007 [−0,037; 0,022] |

Với A1, phép so sánh này không có thông tin vì router chỉ chọn một worker. CI chứa 0 nghĩa là chưa phát hiện được năng lực định tuyến, không chứng minh là không có; ví dụ, CI của A4 vẫn cho phép mức tăng tới 0,040.

### 4.3. Mức đồng thuận giữa các router (Cohen's κ)

|  | A2 | A3 | A4 | A5 | A6 | A7 | A8 |
|---|---|---|---|---|---|---|---|
| A2 |  | 0,13 | 0,24 | −0,02 | 0,35 | 0,46 | 0,36 |
| A3 |  |  | 0,15 | −0,05 | 0,09 | 0,05 | 0,09 |
| A4 |  |  |  | −0,01 | 0,09 | 0,52 | 0,09 |
| A5 |  |  |  |  | 0,00 | 0,00 | 0,00 |
| A6 |  |  |  |  |  | 0,16 | 0,94 |
| A7 |  |  |  |  |  |  | 0,16 |

A1 không có trong bảng vì chỉ chọn một worker, nên κ với mọi router bằng 0. A6 và A8 gần như trùng nhau (κ = 0,94), do cùng model và cùng prompt. A3 và A7 cùng base model nhưng gần như không đồng thuận (κ = 0,05).

### 4.4. Độ tin cậy

- **Lỗi:** 0/277 quyết định không hợp lệ ở mọi router, và 0 lần retry vận chuyển. A8 không có lỗi định dạng nào.
- **Tất định:** gửi lại 30 bài, chỉ A4 đổi quyết định (2/30; xác suất lệch tối đa 0,09). A6 giữ nguyên lựa chọn nhưng xác suất lệch tới 0,08.
- **Hiệu chỉnh xác suất (ECE, càng thấp càng tốt):**

| ID | A1 | A2 | A3 | A4 | A5 | A6 | A7 |
|---|---|---|---|---|---|---|---|
| ECE | 0,289 | 0,213 | 0,193 | 0,182 | 0,075 | 0,142 | 0,165 |

A8 không có xác suất. ECE thấp của A5 không có nghĩa là chọn tốt hơn. Với A1, SDK cảnh báo checkpoint có tham số nhiệt độ không hợp lệ, nên không nên diễn giải confidence của nó. Dữ liệu biểu đồ reliability nằm ở `results/test/summary_test.json`.

## 5. Kiểm định

### 5.1. Kiểm định xác nhận (McNemar chính xác, p chưa hiệu chỉnh)

| So sánh | Δ pass@1 | Chỉ bên trái đúng | Chỉ bên phải đúng | p |
|---|---|---|---|---|
| A1 so với B2 | 0,000 | 0 | 0 | 1,000 |
| A2 so với B2 | −0,087 | 14 | 38 | **0,0012** |
| A3 so với B2 | −0,072 | 14 | 34 | **0,0055** |
| A3 so với A7 | −0,004 | 22 | 23 | 1,000 |

Hiệu chỉnh Holm sẽ áp trên cả họ khi có so sánh thứ 5 của Tầng B. Dù p của so sánh đó là bao nhiêu, p hiệu chỉnh của A2 và A3 so với B2 không vượt quá lần lượt 0,006 và 0,022, nên hai kết quả này vẫn dưới 0,05.

p = 1,000 ở A3 so với A7 **không** có nghĩa là hai router tương đương; dữ liệu chỉ chưa cho thấy khác biệt.

### 5.2. So sánh khám phá (không gắn p)

| Cặp | Δ pass@1 [CI 95%] | Chỉ bên trái đúng / chỉ bên phải đúng |
|---|---|---|
| A4 − A3 | 0,014 [−0,029; 0,058] | 21 / 17 |
| A5 − A3 | 0,004 [−0,032; 0,040] | 14 / 13 |
| A4 − A2 | 0,029 [−0,011; 0,069] | 20 / 12 |
| A5 − A2 | 0,018 [−0,032; 0,069] | 26 / 21 |
| A6 − A7 | 0,025 [−0,022; 0,072] | 25 / 18 |
| A6 − A8 | 0,004 [0,000; 0,011] | 1 / 0 |
| A6 − B1 | 0,032 [−0,022; 0,090] | 36 / 27 |
| A4 − B1 | 0,018 [−0,022; 0,058] | 18 / 13 |
| A3 − B1 | 0,004 [−0,029; 0,036] | 12 / 11 |
| A2 − B1 | −0,011 [−0,058; 0,036] | 21 / 24 |

## 6. Trả lời các câu hỏi nghiên cứu

- **B0–B6 (sàn và trần):** khoảng từ Random tới Oracle là 0,654–0,834. Luôn chọn W_D đã đi được 36% khoảng đó mà không cần router.
- **RQ1, các decision model mở khác nhau thế nào (A1–A3):** chúng khác nhau ở kiểu thiên lệch. A1 luôn chọn W_D, A2 chọn theo vị trí, A3 thiên về W_E (71%). Điểm cao của A1 phản ánh W_D mạnh trên test, không phản ánh khả năng định tuyến.
- **Mở so với đóng (A4–A5 so với A2–A3):** chênh lệch 0,004–0,029, mọi CI đều chứa 0. Chưa thấy khoảng cách rõ ràng.
- **RQ2, lợi thế của việc huấn luyện để ra quyết định (A3 so với A7):** chưa thấy lợi thế về pass@1 (Δ = −0,004; p = 1,000). Tuy nhiên hai router chọn rất khác nhau, và A3 ít nhạy thứ tự hơn trên dev (25% so với 87%).
- **A8, dùng free-form:** không có lỗi định dạng, và pass@1 gần như bằng bản constrained (0,671 so với 0,675, khác nhau 1 bài). Trong thiết lập này, ràng buộc đầu ra không mang lại lợi ích đáng kể.

## 7. Token, chi phí và độ trễ

**Giới hạn khi đọc mục này:** router chỉ được gọi một lần và chỉ trả một nhãn. Chênh lệch chi phí tính bằng USD vì vậy chủ yếu phản ánh **worker mà router chọn**, không phản ánh hiệu quả chi phí của chính router.

### 7.1. Token mỗi bài (TB = trung bình, TV = trung vị)

| ID | pass@1 | Router vào TB / TV | Router ra TB / TV | Đầu vào router (tokenizer Laya) | Worker vào TB / TV | Worker ra TB / TV | Tỉ lệ token router |
|---|---|---|---|---|---|---|---|
| B0 | 0,654 | 0 / 0 | 0 / 0 | 0 | 106 / 98 | 72 / 63 | 0% |
| B1 | 0,643 | 0 / 0 | 0 / 0 | 0 | 105 / 97 | 51 / 38 | 0% |
| B2 | 0,718 | 0 / 0 | 0 / 0 | 0 | 109 / 101 | 156 / 146 | 0% |
| B3 | 0,747 | 0 / 0 | 0 / 0 | 0 | 95 / 87 | 61 / 48 | 0% |
| B4 | 0,614 | 0 / 0 | 0 / 0 | 0 | 95 / 87 | 38 / 28 | 0% |
| B6 | 0,834 | 0 / 0 | 0 / 0 | 0 | 98 / 91 | 50 / 31 | 0% |
| A1 | 0,718 | 250 / 244 | 0 / 0 | 250 | 109 / 101 | 156 / 146 | 48% |
| A2 | 0,632 | 226 / 218 | 79 / 79 | 250 | 105 / 100 | 69 / 39 | 64% |
| A3 | 0,646 | 293 / 285 | 0 / 0 | 250 | 106 / 99 | 82 / 43 | 61% |
| A4 | 0,661 | 531 / 524 | 50 / 50 | 250 | 104 / 97 | 71 / 39 | 77% |
| A5 | 0,650 | 313 / 306 | 0 / 0 | 250 | 105 / 97 | 55 / 38 | 66% |
| A6 | 0,675 | 264 / 256 | 0 / 0 | 276 | 105 / 99 | 107 / 115 | 56% |
| A7 | 0,650 | 258 / 250 | 3 / 3 | 276 | 105 / 99 | 73 / 37 | 59% |
| A8 | 0,671 | 264 / 256 | 3 / 3 | 276 | 105 / 99 | 107 / 116 | 56% |

Jev và Luna không công bố tokenizer, nên token của chúng là số do API báo. Cột "tokenizer Laya" dùng chung một tokenizer để so lượng đầu vào.

![Token router và worker](figures/tokens_test.png)

### 7.2. Chi phí hệ theo ba cách đo

| ID | (a) Token | (b) M8 | (c) USD / 1.000 bài | (a) / B2 | (b) / B2 | (c) / B2 | Token / bài đúng [CI] | M8 / bài đúng [CI] | Tỉ lệ USD router |
|---|---|---|---|---|---|---|---|---|---|
| B0 | 178 | 1087 | 0,752 | 0,67× | 0,59× | 0,41× | 272 [251; 296] | 1662 [1537; 1806] | 0% |
| B1 | 156 | 1047 | 0,561 | 0,59× | 0,56× | 0,31× | 243 [221; 271] | 1630 [1478; 1819] | 0% |
| B2 | 265 | 1858 | 1,830 | 1,00× | 1,00× | 1,00× | 369 [340; 403] | 2586 [2383; 2820] | 0% |
| B3 | 156 | 1094 | – | 0,59× | 0,59× | – | 209 [193; 229] | 1464 [1349; 1602] | – |
| B4 | 134 | 201 | 0,110 | 0,50× | 0,11× | 0,06× | 218 [197; 245] | 327 [295; 367] | 0% |
| B6 | 148 | 471 | 0,317 | 0,56× | 0,25× | 0,17× | 178 [165; 192] | 565 [487; 650] | 0% |
| A1 | 515 | 1963 | 1,850 | 1,94× | 1,06× | 1,01× | 717 [664; 779] | 2732 [2520; 2978] | 1% |
| A2 | 478 | 3768 | 0,739 | 1,80× | 2,03× | 0,40× | 757 [692; 836] | 5965 [5454; 6586] | 4% |
| A3 | 482 | 9196 | 1,053 | 1,81× | 4,95× | 0,58× | 745 [682; 823] | 14230 [13077; 15648] | 10% |
| A4 | 757 | – | 0,795 | 2,85× | – | 0,43× | 1146 [1053; 1257] | – | 3% |
| A5 | 473 | – | 0,635 | 1,78× | – | 0,35× | 728 [667; 802] | – | 5% |
| A6 | 476 | 3084 | 1,221 | 1,79× | 1,66× | 0,67× | 705 [650; 771] | 4569 [4199; 5011] | 7% |
| A7 | 439 | 8125 | 1,040 | 1,65× | 4,37× | 0,57× | 675 [617; 744] | 12503 [11472; 13735] | 25% |
| A8 | 480 | 3126 | 1,202 | 1,81× | 1,68× | 0,66× | 715 [658; 782] | 4655 [4277; 5105] | 5% |

- **(b) M8** = số tỉ tham số × token. A4, A5 để trống vì không công bố kích thước.
- **(c) USD** là chi phí vận hành theo triển khai thực tế: giá API, hoặc GPU/CPU-giây của một request riêng lẻ × đơn giá Modal. Đây là cận trên so với chạy theo batch. B3 để trống vì W_B không được đo tốc độ.

CI của chênh lệch chi phí mỗi bài so với B2:

| ID | (a) token: TB / TV | (b) M8: TB / TV | (c) USD / 1.000 bài: TB / TV |
|---|---|---|---|
| B0 | [−91; −84] / [−89; −80] | [−795; −747] / [−773; −711] | [−1,12; −1,04] / [−1,08; −0,97] |
| B1 | [−114; −105] / [−110; −99] | [−842; −780] / [−811; −746] | [−1,32; −1,22] / [−1,27; −1,16] |
| B3 | [−114; −104] / [−109; −98] | [−796; −731] / [−763; −686] | – |
| B4 | [−137; −126] / [−133; −119] | [−1701; −1614] / [−1670; −1568] | [−1,78; −1,66] / [−1,70; −1,53] |
| B6 | [−123; −110] / [−120; −111] | [−1454; −1319] / [−1512; −1392] | [−1,59; −1,44] / [−1,53; −1,41] |
| A1 | [247; 252] / [242; 246] | [104; 106] / [102; 104] | [0,02; 0,02] / [0,02; 0,02] |
| A2 | [206; 220] / [195; 211] | [1833; 1987] / [1835; 2028] | [−1,18; −1,00] / [−1,24; −1,09] |
| A3 | [209; 223] / [197; 216] | [7253; 7425] / [7194; 7336] | [−0,85; −0,70] / [−0,97; −0,78] |
| A4 | [485; 499] / [474; 487] | – | [−1,11; −0,96] / [−1,15; −1,04] |
| A5 | [202; 213] / [198; 211] | – | [−1,25; −1,14] / [−1,21; −1,11] |
| A6 | [203; 219] / [241; 247] | [1131; 1322] / [1687; 1729] | [−0,72; −0,50] / [0,08; 0,08] |
| A7 | [166; 180] / [154; 167] | [6170; 6365] / [6004; 6279] | [−0,87; −0,71] / [−0,94; −0,81] |
| A8 | [207; 222] / [244; 250] | [1174; 1360] / [1708; 1750] | [−0,74; −0,52] / [0,05; 0,05] |

### 7.3. Kết luận chi phí có đứng vững không?

Kendall τ giữa các xếp hạng chi phí: (a)–(b) 0,67; (a)–(c) 0,60; (b)–(c) 0,35. Xếp hạng trên 11 cấu hình có đủ ba cách đo (không có B3, A4, A5), từ rẻ tới đắt:

| Cách đo | Thứ tự |
|---|---|
| (a) Token | B4, B6, B1, B0, B2, A7, A6, A2, A8, A3, A1 |
| (b) M8 | B4, B6, B1, B0, B2, A1, A6, A8, A2, A7, A3 |
| (c) USD | B4, B6, B1, A2, B0, A7, A3, A8, A6, B2, A1 |

- **Đứng vững qua cả ba:** B4, B6, B1 và B0 rẻ hơn B2; A1 đắt hơn B2. B4, B6, B1 luôn là ba cấu hình rẻ nhất.
- **Không đứng vững:** A2, A3, A6, A7, A8 đắt hơn B2 theo (a) và (b) nhưng rẻ hơn theo (c).
- **A6 và A8 theo USD:** rẻ hơn B2 về trung bình nhưng đắt hơn một chút về trung vị, vì ở hơn nửa số bài chúng vẫn chọn W_D và phải trả thêm phí router.

### 7.4. Pareto

![pass@1 theo chi phí hệ](figures/pareto_test.png)

Thanh ngang và dọc là CI 95%. A4, A5 không có ở hình trái (thiếu M8); B3 không có ở hình phải (thiếu USD). B6 không triển khai được vì cần biết trước đáp án.

X được ghi là **trội hơn** Y khi CI của chênh lệch cặp nằm hẳn về phía có lợi ở ít nhất một trục, và không có phần nào ở phía bất lợi trên trục còn lại.

- **Theo token:** B2 trội hơn cả 8 router.
- **Theo M8:** B2 trội hơn cả 6 router có M8 (A1, A2, A3, A6, A7, A8).
- **Theo USD:** chỉ phân định được B2 trội hơn A1. So với A2–A8, B2 chính xác hơn nhưng đắt hơn, nên chưa phân định.
- **Không router nào trội hơn B2** theo bất kỳ cách đo nào.

Danh sách đầy đủ các cặp ở `report_analysis.json`.

### 7.5. Độ trễ

| ID | Nơi chạy router | Router: trung vị (s) | Router: p90 (s) | Đầu cuối: trung vị (s) | Đầu cuối: p90 (s) |
|---|---|---|---|---|---|
| B0 | – | 0,00 | 0,00 | 3,26 | 5,30 |
| B1 | – | 0,00 | 0,00 | 2,05 | 4,81 |
| B2 | – | 0,00 | 0,00 | 8,33 | 12,26 |
| B4 | – | 0,00 | 0,00 | 0,41 | 0,87 |
| B6 | – | 0,00 | 0,00 | 0,45 | 3,54 |
| A1 | CPU máy cục bộ | 1,46 | 1,62 | 9,83 | 13,88 |
| A2 | Modal L4 | 0,14 | 0,17 | 2,02 | 9,30 |
| A3 | Modal A100-80GB | 0,14 | 0,15 | 2,43 | 11,45 |
| A4 | API (gồm mạng) | 0,54 | 0,61 | 2,62 | 10,61 |
| A5 | API (gồm mạng) | 0,51 | 0,54 | 2,57 | 6,06 |
| A6 | Modal L4 | 0,42 | 0,46 | 6,88 | 11,68 |
| A7 | API (gồm mạng) | 0,67 | 0,86 | 2,63 | 11,37 |
| A8 | Modal L4 | 0,26 | 0,28 | 6,79 | 11,56 |

Độ trễ worker là **ước lượng đã kiểm chứng** (mục 8). Độ trễ API gồm cả mạng; các router trên Modal được đo trong container nên không gồm mạng. Hai nhóm này vì vậy không so trực tiếp được. A1 được đo khi máy còn điều khiển các luồng API và Modal chạy song song.

Đầu cuối của A1, A6, A8 chậm hơn chủ yếu vì W_D sinh nhiều token (kế hoạch rồi mới code), không phải vì router chậm.

## 8. Kiểm chứng bằng worker thật

Chọn 30 bài test (seed 2026), chạy lại đúng các batch gốc cho cả 4 worker, rồi gửi từng bài riêng lẻ để đo độ trễ.

| Worker | Khớp ma trận | Đổi đúng/sai khi gửi riêng lẻ | Văn bản trùng bản gốc: batch / riêng lẻ | Sai số độ trễ trung vị (ngưỡng 15%) |
|---|---|---|---|---|
| W_A | 30/30 | 0 | 30 / 29 | 4,4% |
| W_D | 30/30 | 0 | 25 / 21 | 0,4% |
| W_E | 30/30 | 0 | 27 / 28 | 3,0% |
| W_F | 30/30 | 0 | 27 / 27 | 4,4% |

Cả 8 router khớp 30/30 giữa tra ma trận và chạy thật. Worker không tái lập từng chữ (11/120 đầu ra batch khác bản gốc), nhưng không bài nào đổi kết quả. Với 0/30, tỉ lệ đổi thật của mỗi worker vẫn có thể lên tới khoảng 10% (cận trên 95%).

## 9. Chi phí thí nghiệm thực tế (USD)

| Giai đoạn | Modal | OpenRouter |
|---|---|---|
| 2 | 0,357 | 0,002 |
| 3 | 0,750 | 0,149 |
| 4 | 0,097 | 0,000 |
| 5 | 0,813 | 0,087 |
| **Tổng** | 2,02 | 0,24 |

Giai đoạn 2–3 gồm cả thiết kế ban đầu. Mọi nguồn đều dưới trần 5 USD. OpenAI không trả chi phí qua API nên sổ ghi 0; tính từ token đã log × giá niêm yết trong `pricing.yaml` (0,10 USD / 1 triệu token vào) thì khoảng **0,03 USD**. Số này cần đối chiếu với trang billing.

## 10. Kết quả trên dev (phụ)

### 10.1. Điều kiện chính v2

| ID | Cấu hình | pass@1 [CI 95%] | Δ so với B2 [CI 95%] | G | GapClosed | Regret | Acc bài phân biệt | Cứu / làm hỏng |
|---|---|---|---|---|---|---|---|---|
| B0 | Random trong pool | 0,625 [0,545; 0,703] | −0,015 [−0,070; 0,040] | −0,10 | 0,00 | 0,165 | 0,529 | – |
| B1 | Luôn W_E (tốt nhất trên dev) | 0,670 [0,580; 0,760] | 0,030 [−0,050; 0,120] | 0,20 | 0,27 | 0,120 | 0,657 | 11 / 8 |
| B2 | **Luôn W_D (mốc chính)** | 0,640 [0,540; 0,730] | – | 0,00 | 0,09 | 0,150 | 0,571 | 0 / 0 |
| B3 | Luôn W_B (ngoài pool) | 0,710 [0,620; 0,800] | 0,070 [0,000; 0,150] | 0,47 | 0,52 | 0,080 | 0,714 | 11 / 4 |
| B4 | Luôn W_A (rẻ nhất) | 0,600 [0,500; 0,690] | −0,040 [−0,130; 0,050] | −0,27 | −0,15 | 0,190 | 0,457 | 8 / 12 |
| B5 | Oracle | 0,790 [0,710; 0,870] | 0,150 [0,080; 0,220] | 1,00 | 1,00 | 0,000 | 1,000 | 15 / 0 |
| B6 | Oracle rẻ nhất | 0,790 [0,710; 0,870] | 0,150 [0,080; 0,220] | 1,00 | 1,00 | 0,000 | 1,000 | 15 / 0 |
| A1 | Laya | 0,640 [0,540; 0,730] | 0,000 [0,000; 0,000] | 0,00 | 0,09 | 0,150 | 0,571 | 0 / 0 |
| A2 | Drex v1.5 | 0,650 [0,560; 0,740] | 0,010 [−0,070; 0,090] | 0,07 | 0,15 | 0,140 | 0,600 | 8 / 7 |
| A3 | PPLX decider 27B | 0,680 [0,590; 0,770] | 0,040 [−0,030; 0,110] | 0,27 | 0,33 | 0,110 | 0,686 | 8 / 4 |
| A4 | Jev 1.14 | 0,640 [0,540; 0,730] | 0,000 [−0,070; 0,070] | 0,00 | 0,09 | 0,150 | 0,571 | 6 / 6 |
| A5 | GPT-6 Luna | 0,670 [0,580; 0,760] | 0,030 [−0,050; 0,120] | 0,20 | 0,27 | 0,120 | 0,657 | 11 / 8 |
| A6 | Qwen2.5-7B, constrained | 0,650 [0,560; 0,740] | 0,010 [−0,050; 0,070] | 0,07 | 0,15 | 0,140 | 0,600 | 6 / 5 |
| A7 | Qwen3.8-27B, constrained | 0,660 [0,570; 0,750] | 0,020 [−0,050; 0,090] | 0,13 | 0,21 | 0,130 | 0,629 | 8 / 6 |
| A8 | Qwen2.5-7B, free-form | 0,650 [0,560; 0,740] | 0,010 [−0,050; 0,070] | 0,07 | 0,15 | 0,140 | 0,600 | 6 / 5 |

Trên dev, A3 cao nhất trong nhóm router (+0,040 so với W_D) nhưng CI chứa 0; trên test dấu đảo lại (−0,072). W_E tốt hơn W_D trên dev (0,67 so với 0,64) nhưng kém hơn trên test (0,643 so với 0,718). Router thiên về W_E vì vậy trông tốt trên dev và kém trên test.

### 10.2. Token và chi phí trên dev

| ID | pass@1 | Router vào TB / TV | Router ra TB / TV | Đầu vào router (tokenizer Laya) | Worker vào TB / TV | Worker ra TB / TV | Tỉ lệ token router |
|---|---|---|---|---|---|---|---|
| B0 | 0,625 | 0 / 0 | 0 / 0 | 0 | 110 / 102 | 73 / 65 | 0% |
| B1 | 0,670 | 0 / 0 | 0 / 0 | 0 | 109 / 100 | 56 / 39 | 0% |
| B2 | 0,640 | 0 / 0 | 0 / 0 | 0 | 114 / 104 | 157 / 146 | 0% |
| B3 | 0,710 | 0 / 0 | 0 / 0 | 0 | 100 / 90 | 63 / 54 | 0% |
| B4 | 0,600 | 0 / 0 | 0 / 0 | 0 | 100 / 90 | 37 / 28 | 0% |
| B6 | 0,790 | 0 / 0 | 0 / 0 | 0 | 102 / 94 | 47 / 30 | 0% |
| A1 | 0,640 | 252 / 248 | 0 / 0 | 252 | 114 / 104 | 157 / 146 | 48% |
| A2 | 0,650 | 230 / 221 | 79 / 79 | 252 | 110 / 100 | 69 / 39 | 63% |
| A3 | 0,680 | 297 / 288 | 0 / 0 | 252 | 111 / 103 | 91 / 55 | 60% |
| A4 | 0,640 | 535 / 526 | 50 / 50 | 252 | 109 / 102 | 72 / 40 | 76% |
| A5 | 0,670 | 317 / 310 | 0 / 0 | 252 | 109 / 100 | 58 / 38 | 66% |
| A6 | 0,650 | 269 / 260 | 0 / 0 | 278 | 110 / 102 | 102 / 104 | 56% |
| A7 | 0,660 | 262 / 253 | 3 / 3 | 278 | 109 / 100 | 65 / 38 | 60% |
| A8 | 0,650 | 269 / 260 | 3 / 3 | 278 | 110 / 102 | 101 / 100 | 56% |

| ID | (a) Token | (b) M8 | (c) USD / 1.000 bài | (a) / B2 | (b) / B2 | (c) / B2 | Token / bài đúng [CI] | M8 / bài đúng [CI] | Tỉ lệ USD router |
|---|---|---|---|---|---|---|---|---|---|
| B0 | 183 | 1121 | 0,769 | 0,68× | 0,59× | 0,42× | 293 [256; 340] | 1793 [1569; 2082] | 0% |
| B1 | 165 | 1105 | 0,608 | 0,61× | 0,58× | 0,33× | 246 [212; 290] | 1649 [1419; 1944] | 0% |
| B2 | 271 | 1896 | 1,847 | 1,00× | 1,00× | 1,00× | 423 [365; 504] | 2962 [2557; 3531] | 0% |
| B3 | 162 | 1138 | – | 0,60× | 0,60× | – | 229 [202; 264] | 1602 [1411; 1849] | – |
| B4 | 137 | 205 | 0,107 | 0,51× | 0,11× | 0,06× | 228 [194; 273] | 342 [291; 409] | 0% |
| B6 | 148 | 420 | 0,267 | 0,55× | 0,22× | 0,14× | 188 [168; 213] | 532 [417; 664] | 0% |
| A1 | 523 | 2002 | 1,867 | 1,93× | 1,06× | 1,01× | 817 [710; 969] | 3128 [2702; 3725] | 1% |
| A2 | 487 | 3835 | 0,732 | 1,80× | 2,02× | 0,40× | 750 [652; 881] | 5900 [5124; 6937] | 4% |
| A3 | 498 | 9401 | 1,136 | 1,84× | 4,96× | 0,61× | 733 [639; 862] | 13825 [12149; 16124] | 9% |
| A4 | 766 | – | 0,804 | 2,83× | – | 0,44× | 1197 [1040; 1416] | – | 3% |
| A5 | 483 | – | 0,657 | 1,78× | – | 0,36× | 721 [632; 838] | – | 5% |
| A6 | 480 | 3152 | 1,183 | 1,77× | 1,66× | 0,64× | 739 [640; 872] | 4849 [4193; 5743] | 7% |
| A7 | 439 | 8220 | 0,943 | 1,62× | 4,34× | 0,51× | 665 [578; 783] | 12455 [10891; 14598] | 28% |
| A8 | 482 | 3159 | 1,140 | 1,78× | 1,67× | 0,62× | 742 [643; 876] | 4860 [4197; 5759] | 5% |

### 10.3. Độ nhạy với thiết kế đầu vào

Thiết kế ban đầu dùng card có tín hiệu chi phí, mô tả phương án để trống và thứ tự cố định (W_A đứng đầu). Khi đó 6/8 router (A2, A4–A8) chọn W_A ở ít nhất 99% số bài dev. Sau khi bỏ tín hiệu chi phí, thống nhất mô tả phương án và xoay thứ tự, chỉ còn A1 và A5 suy biến, nhưng vào worker khác: A1 vào W_D, A5 vào W_E.

Như vậy lựa chọn của router phụ thuộc mạnh vào cách trình bày đầu vào. Điều kiện v2 được duyệt và chốt luật trước khi chạy, chỉ sửa một vòng, và không dựa trên accuracy.

## 11. Hạn chế

- **B2 được chọn trên test**, nên có lợi thế so với các router (mục 3).
- **Một pool, một dataset, một câu hỏi.** Chỉ 106 bài phân biệt, nên các chênh lệch nhỏ giữa router chưa phân định được.
- **Agent card có thể chưa đủ thông tin.** Router không có ví dụ hay số liệu năng lực của từng worker. Kết quả không tách được "router kém" khỏi "đầu vào không đủ để quyết định".
- **Phiên bản model qua API:** Drex hosted từng đổi model sau cùng một tên (lý do phải tự host A2). Jev không tất định. Luna không có bản ghim theo ngày. Với A7, API chỉ xác nhận provider Cerebras, không xác nhận biến thể fp16.
- **Chi phí (c)** dựa trên request riêng lẻ và đơn giá Modal ngày 2026-12-11. Chi phí của Laya giả định dùng 1 lõi CPU.
- **Mục 4.2** là phân tích thêm sau khi thấy kết quả.

**Phân tích bổ sung H1 (khám phá, trên toàn bộ 377 bài, tách khỏi các kết luận xác nhận ở trên).** Để xem đề bài có đủ thông tin chọn worker hay không, một bộ phân loại nhỏ được học từ nhãn thật và đánh giá bằng CV lồng nhau. Nó cũng không vượt single-best: Δ = −0,003 [−0,022; 0,017], p hoán vị = 0,758. Vì vậy, không thể quy kết quả của A2–A8 chỉ cho router. H1 cũng không chứng minh khoảng oracle là nhiễu, vì phép thử dễ bỏ sót mức tăng nhỏ (khoảng 0,03). Chi tiết: [h1_learnability_report.md](h1_learnability_report.md).

## 12. Sai khác so với đề bài

| Nội dung | Đề bài | Thực tế | Lý do |
|---|---|---|---|
| A2 | Hosted hoặc tự host | Tự host v1.5 trên L4 | API đã ngừng v1.5 và âm thầm trả model khác |
| A3 | OpenRouter | Tự host trên A100-80GB | Không provider nào phục vụ model này |
| Card | `t1`, có tín hiệu chi phí | `t1-nocost` | Mục tiêu là độ đúng; card có chi phí khiến router dồn về W_A |
| Thứ tự phương án | Cố định | Xoay cân bằng theo bài, seed 2026 | Thứ tự cố định gắn W_A với vị trí 1 |
| Mô tả phương án | Không quy định | ID worker cho mọi router | Đồng nhất giao diện giữa các adapter |
| Chi phí (c) | Giá tham chiếu theo token | Chi phí theo triển khai thực tế | Đa số model mở không có giá công khai |
| Token worker | `cost_log.json` | Log gốc `raw/W_*.jsonl` | `cost_log.json` chỉ có số tổng |
| Kiểm chứng 30 bài | Chạy worker được chọn | Chạy lại batch gốc cho cả 4 worker, thêm request riêng lẻ | vLLM không bất biến theo batch |
| Phân tích 4.2 và hình Pareto theo USD | Không có | Thêm | Giúp diễn giải kết quả |

Các thay đổi thiết kế đều đã được duyệt trước khi đóng băng; chi tiết ở `CHANGELOG.md`.

## 13. Tệp và cách tái lập

Từ `experiments/orchestrator_eval/`, dùng `.venv` của pilot:

```powershell
python run.py --router A1 A2 A3 A4 A5 A6 A7 A8 --session stage5
python metrics.py --split test --tag test
python determinism.py --split test
python verify_workers.py --split test --report-only
python ../../docs/orchestrator_eval/report_analysis.py
```

Lệnh đầu bỏ qua các bài đã có log; các lệnh còn lại chỉ tính lại từ log, không gọi model.

- Quyết định: `logs/test/`, `logs/determinism/`; đầu ra worker: `logs/verify_test/`; sổ chi tiêu: `logs/spend_log.jsonl`.
- Bảng số liệu: `results/test/` và `results/dev/`.
- Hình và thống kê bổ sung: `docs/orchestrator_eval/figures/`, `report_analysis.json`.
- Kết quả Giai đoạn 5: commit `759fe8f`.
