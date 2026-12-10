# Tiêu chí chọn agent pool – Trục MBPP+ (routing một bước)

> **Trạng thái:** Đã chốt · **Ngày chốt:** 2026-12-09 · **Phiên bản:** v0.6
> Tiêu chí được chốt **trước** khi chạy ma trận ứng viên và áp dụng **sau** khi có kết quả trên tập dev. Mọi thay đổi sau ngày chốt phải ghi vào mục *Lịch sử thay đổi*.

## 1. Mục tiêu

Câu hỏi nghiên cứu: *Orchestrator có chọn đúng worker cho từng bài và cân bằng được chất lượng với chi phí hay không?*

Pool phải thỏa các điều kiện cần để phép đo phân biệt được các orchestrator. Nếu thiếu, kết quả "các orchestrator ngang nhau" có thể do pool gây ra, không phản ánh năng lực của orchestrator.

## 2. Định nghĩa

| Ký hiệu | Định nghĩa |
|---|---|
| `S_w` | Tập bài worker `w` giải đúng (pass **plus**, greedy, chạy 1 lần) |
| **BSW** | `max_w |S_w| / n` – worker đơn tốt nhất |
| **Oracle** | `|S_1 ∪ S_2 ∪ … | / n` – bài có ít nhất một worker giải được |
| **Gap** | Oracle − BSW |
| **Chi phí** `c_w` | `N_w × (token vào + token ra)`, với `N_w` là số tham số (xấp xỉ FLOPs). GPU-giây được ghi riêng để đối chiếu |
| **Nhiễu** `ε` | Số bài đổi kết quả khi chạy lại cùng một worker (W_B, 2 lần trên dev, lần 2 xáo thứ tự prompt) |
| **Dev / Test** | 100 / 277 bài, chia ngẫu nhiên với **seed 2026** trên 377 bài (bỏ `Mbpp/793` trước khi chia vì bài này có 0 test Plus (pass với mọi code); bài này vẫn được sinh và ghi log nhưng không tính vào metric), lưu danh sách ID ra file |
| **Độ phủ** `p` | `|S_rẻ ∩ S_BSW| / |S_BSW|` – tỉ lệ bài BSW giải được mà worker rẻ nhất cũng giải được |

## 3. Tiêu chí

| # | Tiêu chí | Ngưỡng | Lý do |
|---|---|---|---|
| **C1** | Đủ khoảng trống | Gap ≥ 5 điểm **và** cận dưới CI 95% (bootstrap trên dev) > `ε/n` | Gap là phần cải thiện tối đa so với luôn chọn BSW. 5 điểm ≈ 14 bài test; dưới mức này, chênh lệch giữa các orchestrator khó đạt ý nghĩa thống kê (McNemar) |
| **C2** | Không có worker thừa | Loại `A` nếu ∃ `B`: `S_A ⊆ S_B` và `c_A ≥ c_B`. Worker được giữ phải thỏa (i) có số bài "chỉ mình nó giải được" > `ε`, **hoặc** (ii) là worker rẻ nhất trong tổ hợp và `p ≥ 50%` *(đã chốt; vẫn báo cáo độ nhạy 30/50/70%)* | Oracle không bao giờ chọn worker bị trội; nó chỉ thêm một phương án sai. (ii) giữ worker rẻ vì vai trò chi phí: với `c_rẻ/c_BSW ≈ 0,21`, `p = 50%` ứng với tiềm năng tiết kiệm tối đa ≈ 39% so với luôn dùng BSW. Ngưỡng này mang tính quy ước nên bắt buộc báo cáo độ nhạy |
| **C3** | Có ≥ 2 tầng chi phí | Ít nhất 1 worker ≤ 3B và 1 worker ≥ 7B | Cần để đo vế chi phí; là phương án dự phòng khi C1 không thỏa |
| **C4** | Kích thước pool | 3–4 worker | 2 worker thì routing suy biến thành nhị phân; trên 4 làm tăng chi phí và không gian nhãn, gây bất lợi không đều cho các decision model có đầu ra cấu trúc |
| **C5** | Đoán được từ đề *(báo cáo, không loại)* | Router kNN trên embedding của đề, leave-one-out trên dev, so với BSW và random | Gap đo khả năng khi đã biết đáp án. kNN thắng là điều kiện đủ để có tín hiệu; kNN thua thì chưa kết luận được |
| **C6** | Không rò rỉ trong agent card | Chỉ mô tả thuộc tính có trước khi chạy (xem mục 7) | Tránh đưa thông tin từ ma trận kết quả vào đầu vào của orchestrator |

### 3.1. Metric dùng để áp tiêu chí

Mọi metric dưới đây tính **chỉ trên dev** (n = 100), trừ khi ghi khác. `T` là một tổ hợp worker, `w` là một worker, `t` là một bài.

| # | Metric | Định nghĩa | Dùng cho |
|---|---|---|---|
| **M1** | Accuracy của worker | `acc(w) = |S_w| / n`, theo `pass_plus`; báo cáo kèm `pass_base` | Mô tả; xác định `S_w` |
| **M2** | BSW, Oracle, Gap, Random của tổ hợp | `BSW(T) = max_{w∈T} acc(w)`; `Oracle(T) = |∪_{w∈T} S_w| / n`; `Gap(T) = Oracle(T) − BSW(T)`; `Random(T) = trung bình acc(w), w∈T` | C1, mốc so sánh |
| **M3** | CI 95% của Gap | Bootstrap 10.000 lần trên các bài dev, seed 2026, phương pháp percentile; **tính lại cả BSW lẫn Oracle** trong mỗi lần (worker tốt nhất có thể đổi) | C1 |
| **M4** | Nhiễu | `ε` = số bài dev có `pass_plus` khác nhau giữa 2 lần chạy W_B (lần 2 xáo thứ tự prompt); dùng `ε/n` khi so với tỉ lệ | C1, C2(i), tiêu chí hòa |
| **M5** | Đóng góp riêng | `unique(w, T) = |S_w \ ∪_{v∈T, v≠w} S_v|` – số bài chỉ `w` giải được **trong tổ hợp** | C2(i) |
| **M6** | Quan hệ trội | `A` bị trội nếu ∃ `B`: `S_A ⊆ S_B` và `c_A ≥ c_B` | C2, bước 2 |
| **M7** | Độ phủ của worker rẻ | `p(T) = |S_rẻ ∩ S_BSW| / |S_BSW|`, với `rẻ` = worker có `size_b` nhỏ nhất trong `T` | C2(ii) |
| **M8** | Chi phí của một lần gọi | `c(w, t) = size_b(w) × (prompt_tokens + completion_tokens)`; `c_w = Σ_t c(w, t)` | C2, M9, M10 |
| **M9** | Chi phí oracle-rẻ-nhất | Với mỗi bài: chọn worker **rẻ nhất trong số worker giải được**; nếu không ai giải được, chọn worker rẻ nhất của `T` (kết quả đằng nào cũng sai). Cộng `c(w, t)` thực tế từng bài, không dùng giá trung bình | Tiêu chí hòa (bước 4), M10 |
| **M10** | Tiềm năng tiết kiệm | `save(T) = 1 − M9(T) / Σ_t c(BSW, t)` – mức tiết kiệm tối đa so với luôn dùng BSW | C2(ii), bước 6, báo cáo |
| **M11** | Chất lượng output | Tỉ lệ `extraction_failed`; tỉ lệ bị cắt (`finish_reason = length`) theo từng worker | Bước 1, độ tin cậy |
| **M12** | Đoán được từ đề | `acc_kNN(T)`: router kNN (k = 5, cosine trên embedding `bge-small-en-v1.5`, leave-one-out); so với `BSW(T)` và `Random(T)` | C5 |
| **M13** | Phân tích cặp đối chứng | Với cặp `(u, v)`: `|S_u \ S_v|` và `|S_v \ S_u|` | Diễn giải trục tạo bù trừ (mục 5) |
| **M14** | Chi phí Modal thực tế | GPU-giây theo backbone (tách nạp model và sinh) × đơn giá L4, cộng chi phí CPU | Báo cáo, kiểm soát ngân sách |

**Ghi chú:**
- **Chi phí tổ hợp** dùng để phá hòa là **M9** (chi phí của cách routing tốt nhất có thể trong pool), không phải tổng `c_w` của mọi worker. Tổng `c_w` sẽ phạt việc có thêm worker kể cả khi worker đó giúp routing rẻ hơn.
- **Độ nhạy:** lặp lại bước chọn với ngưỡng Gap 0,03 / 0,05 / 0,07 và ngưỡng `p` 30% / 50% / 70%, rồi báo cáo tổ hợp được chọn ở mỗi cặp ngưỡng.
- **Trên test** (chỉ sau khi đóng băng pool): tính lại M2, M3, M10 cho pool đã chọn, để đối chiếu với dev.

## 4. Quy trình áp dụng

**Trước khi chạy**
- [ ] Chốt danh sách ứng viên (mục 5), prompt (mục 6), agent card (mục 7)
- [ ] `check_cards.py` đạt P1–P4 với config worker thật (mục 8)
- [ ] Chốt tham số sinh, tiêu chí pass, file chia dev/test
- [x] Điền **Ngày chốt**: 2026-12-09
- [x] Người dùng duyệt pool {W_A, W_D, W_E, W_F} (2026-12-10)
- [ ] GVHD duyệt

**Sau khi chạy ma trận ứng viên (sinh đủ 378 bài, metric tính trên 377 bài không gồm `Mbpp/793`; chỉ bước chọn pool nhìn dev)**
1. Ứng viên có tỉ lệ trích xuất code thất bại > 10% → sửa prompt hoặc hạ tầng rồi chạy lại, không loại.
2. Loại worker bị trội (C2) trên toàn bộ ứng viên.
3. Duyệt **toàn bộ** tổ hợp 3–4 worker còn lại (6 ứng viên → 35 tổ hợp).
4. Giữ tổ hợp thỏa C1, C2, C3 rồi chọn tổ hợp có gap lớn nhất. Nếu chênh lệch gap ≤ `ε/n`: chọn tổ hợp có chi phí oracle-rẻ-nhất (M9) thấp hơn, rồi đến ít worker hơn.
5. Chạy C5 trên tổ hợp đã chọn và ghi kết quả.
6. Không tổ hợp nào thỏa C1 → chuyển sang đánh giá theo chi phí (chi phí để đạt accuracy bằng BSW), nếu C3 thỏa. Nếu C3 cũng không thỏa → báo cáo MBPP+ như kết quả âm có giải thích.
7. Kiểm tra P5 (mục 8) với pool đã chọn, rồi đóng băng pool và agent card.
8. Đánh giá orchestrator trên 277 bài test, báo cáo cả gap trên test.

## 5. Ứng viên worker

Mỗi ứng viên = **backbone + prompt**. Các ứng viên được sắp thành cặp đối chứng, mỗi cặp chỉ khác **một** trục, để kết quả C2 cho biết trục nào tạo ra tính bù trừ.

| ID | Vai trò (nội bộ) | Backbone (Hugging Face) | Chiến lược / prompt | Tham số | Chi phí tương đối |
|---|---|---|---|---|---|
| **W_A** | Tầng rẻ (C3) | `Qwen/Qwen2.5-Coder-1.5B-Instruct` | direct / `mbpp_direct_v1` | 1.5B | 1.0 |
| **W_B** | Mốc so sánh, dự kiến BSW | `Qwen/Qwen2.5-Coder-7B-Instruct` | direct / `mbpp_direct_v1` | 7B | 4.7 |
| **W_C** | Đối chứng chiến lược | `Qwen/Qwen2.5-Coder-7B-Instruct` | plan_then_code / `mbpp_plan_v1` | 7B | 4.7 |
| **W_D** | Đa dụng có suy luận | `Qwen/Qwen2.5-7B-Instruct` | plan_then_code / `mbpp_plan_v1` | 7B | 4.7 |
| **W_E** | Coder khác họ | `deepseek-ai/deepseek-coder-6.7b-instruct` | direct / `mbpp_direct_v1` | 6.7B | 4.5 |
| **W_F** | Đa dụng khác họ | `meta-llama/Llama-3.1-8B-Instruct` | direct / `mbpp_direct_v1` | 8B | 5.3 |

| Cặp đối chứng | Trục được tách riêng |
|---|---|
| W_A ↔ W_B | Kích thước |
| W_B ↔ W_C | Chiến lược |
| W_C ↔ W_D | Chuyên môn (coder / đa dụng) |
| W_B ↔ W_E, W_D ↔ W_F | Họ model |

**Dự phòng:** `Qwen2.5-Coder-3B-Instruct` thay W_A nếu 1.5B không đủ cho vai trò tầng rẻ. `Qwen2.5-Coder-14B-Instruct` **không dùng** ở lượt này: cần GPU ≥ 40GB (A100, giá gấp ~2,6 lần L4) và phá vỡ điều kiện cùng loại GPU.

**Lưu ý kỹ thuật:** Llama-3.1 là model gated (chấp nhận license, đặt `HF_TOKEN` vào Modal secret); dùng `tokenizer.apply_chat_template` cho mọi model; temperature = 0, seed 2026; `max_new_tokens` 512 (direct) / 1024 (plan_then_code); cùng phiên bản vLLM và cùng loại GPU (L4) cho mọi ứng viên.

## 6. Prompt

`{task_prompt}` là trường `prompt` của EvalPlus MBPP+ v0.2.0 (đã chứa ví dụ `assert`). System prompt chung: `You are a Python programmer.`

**`mbpp_direct_v1`**
```text
Write a Python function that solves the task below. Return only the complete function in a single ```python code block, with no explanation.

{task_prompt}
```

**`mbpp_plan_v1`**
```text
First write a short numbered plan (at most 5 steps) for solving the task below. Then write the complete function in a single ```python code block. Do not write anything after the code block.

{task_prompt}
```

**Trích xuất code (chung cho mọi worker):** lấy khối ```` ```python ```` **cuối cùng**; không có khối nào → ghi `extraction_failed`, tính là fail.

## 7. Agent card

**Nguyên tắc**
1. Một nguồn duy nhất: `agent_cards.yaml`. Mô tả được **sinh tự động** bằng `render_cards.py` từ một template cố định, không viết tay.
2. Chỉ dùng thuộc tính có trước khi chạy: họ model, kích thước, chuyên môn, chiến lược, chi phí tương đối. Không đưa số liệu benchmark công khai.
3. Tên trung tính (W_A…W_F). Trường `role` và `model` **không** được render cho orchestrator.
4. Tiếng Anh, khớp với đề MBPP+.
5. Mọi orchestrator (Jev, Laya, LLM-baseline) nhận cùng nội dung; adapter chỉ đổi định dạng.

**Template (`t1`)**
```text
{id}: {A|An} {size_b}B-parameter {code-specialized | general-purpose} model ({family}).
{direct: Writes the Python function directly, without a plan; uses fewer output tokens.
 | plan_then_code: Writes a short step-by-step plan first, then the Python function; uses more output tokens.}
Relative cost per token: {relative_cost}.
```

**Card render ra**
```text
W_A: A 1.5B-parameter code-specialized model (Qwen2.5-Coder). Writes the Python function directly, without a plan; uses fewer output tokens. Relative cost per token: 1.0.
W_B: A 7B-parameter code-specialized model (Qwen2.5-Coder). Writes the Python function directly, without a plan; uses fewer output tokens. Relative cost per token: 4.7.
W_C: A 7B-parameter code-specialized model (Qwen2.5-Coder). Writes a short step-by-step plan first, then the Python function; uses more output tokens. Relative cost per token: 4.7.
W_D: A 7B-parameter general-purpose model (Qwen2.5). Writes a short step-by-step plan first, then the Python function; uses more output tokens. Relative cost per token: 4.7.
W_E: A 6.7B-parameter code-specialized model (DeepSeek-Coder). Writes the Python function directly, without a plan; uses fewer output tokens. Relative cost per token: 4.5.
W_F: An 8B-parameter general-purpose model (Llama-3.1). Writes the Python function directly, without a plan; uses fewer output tokens. Relative cost per token: 5.3.
```

**Mục tiêu giao cho orchestrator** *(giống nhau cho mọi orchestrator)*
- **(a) – ĐÃ CHỐT làm điều kiện chính:** "Choose the worker most likely to solve the task correctly." Thước đo chính: pass@1 và tỉ lệ gap thu được; chi phí là chỉ số phụ.
- (b) – *tùy chọn, điều kiện phụ:* "Choose the cheapest worker that is likely to solve the task correctly." Đánh giá theo đường cong chất lượng–chi phí. Chỉ thông qua điều kiện này worker rẻ giữ theo C2(ii) mới được đánh giá đúng vai trò; nếu không chạy (b), ghi vào giới hạn.

**Quy tắc sửa card trên tập dev**
- **Được:** sửa lỗi giao diện – nhãn trả về không hợp lệ, nhầm tên, lỗi parse, quá giới hạn input.
- **Không được:** thêm nội dung rút từ kết quả chạy (ví dụ "W_D handles math-heavy tasks" vì ma trận cho thấy vậy). `check_cards.py` chặn trường ngoài schema và từ đánh giá.
- **Tùy chọn (ablation):** card thuộc tính so với card có hồ sơ năng lực rút từ dev, cả hai chạy trên test, báo cáo như một điều kiện thí nghiệm riêng.
- Mỗi lần sửa: tăng `version` trong YAML, áp dụng cho mọi orchestrator cùng lúc, ghi vào *Lịch sử thay đổi*. Đóng băng trước khi chạy test.

## 8. Kiểm tra agent card

Card "đúng" là card thỏa các tính chất kiểm chứng được dưới đây, **không** phải card giúp orchestrator chọn đúng (đó là thứ đang được đo).

| # | Tính chất | Cách kiểm tra | Tự động? |
|---|---|---|---|
| **P1** | Khớp sự thật | `model` và `prompt_id` khớp config worker thật; `specialization` khớp tên model; `relative_cost` đúng công thức | ✅ `check_cards.py --workers` |
| **P2** | Không rò rỉ | Chỉ trường trong schema; mô tả không chứa từ đánh giá, số liệu, tên benchmark; `role` không lọt vào mô tả | ✅ `check_cards.py` |
| **P3** | Song song | Tỉ lệ độ dài max/min ≤ 1.2 (hiện tại 1.09) | ✅ `check_cards.py [--tokenizer]` |
| **P4** | Phân biệt được | Không trùng id; không hai card giống hệt ở mọi trường hiển thị | ✅ `check_cards.py` |
| **P5** | Dùng được | Chạy thử trên dev (giao thức bên dưới) | ⚙️ Claude Code chạy |
| **P6** | Có người duyệt | Teammate và GVHD duyệt, điền Ngày chốt | 👤 |

**Lệnh**
```bash
python render_cards.py agent_cards.yaml --format text
python check_cards.py agent_cards.yaml --workers <config-worker-thật>.yaml
```
Nếu config worker trong repo có định dạng khác `workers.example.yaml`, sửa hàm `load_workers()` trong `check_cards.py`.

**Giao thức P5 (cho Claude Code)** – chạy **sau** khi đã chọn pool, trên 20 bài dev cố định:
1. Render card cho các worker trong pool: `render_cards.py --ids <pool> --format json`.
2. Với mỗi orchestrator (Jev, Laya, LLM-baseline), gọi trên 20 bài với thứ tự card gốc. Ghi: nhãn trả về, nhãn có hợp lệ không, lỗi parse.
3. Lặp lại với 2 thứ tự xáo trộn (`--shuffle-seed 1`, `--shuffle-seed 2`).
4. Báo cáo cho từng orchestrator:
   - **Tỉ lệ nhãn hợp lệ** – yêu cầu ≥ 95%; thấp hơn → sửa định dạng hoặc adapter (được phép), không sửa nội dung.
   - **Tỉ lệ lựa chọn thay đổi theo thứ tự** (cùng bài, cùng worker được chọn hay không qua 3 thứ tự) và **tỉ lệ chọn vị trí đầu tiên**.
5. Nếu thiên lệch vị trí rõ rệt ở bất kỳ orchestrator nào → khi chạy test, **xáo thứ tự card theo task_id với seed cố định, áp dụng cho mọi orchestrator**, và ghi vào giới hạn.
6. Không dùng kết quả P5 để đánh giá chất lượng routing; 20 bài này vẫn thuộc dev.

## 9. Giới hạn cần ghi trong khóa luận

- **Tính tổng quát:** pool được chủ đích xây dựng để có tính bù trừ, nên kết quả không khẳng định điều phối có lợi với mọi pool.
- **Cỡ mẫu dev nhỏ (100):** dùng CI bootstrap và nhiễu đo được thay vì ước lượng điểm.
- **Winner's curse:** chọn tổ hợp tốt nhất trong 35 tổ hợp làm gap trên dev bị thổi phồng; gap trên test được kỳ vọng nhỏ hơn.
- **Độ nhạy ngưỡng:** báo cáo kết luận với ngưỡng C1 bằng 3 / 5 / 7 điểm.
- **Agent card tối giản:** orchestrator chỉ nhận thuộc tính tiên nghiệm; kết luận về năng lực routing gắn với mức thông tin này.
- **Ngưỡng `p` trong C2(ii) mang tính quy ước** (khác với C1, vốn suy ra từ cỡ mẫu): báo cáo độ nhạy 30/50/70%.

## 10. Tệp liên quan

| Tệp | Nội dung |
|---|---|
| `agent_cards.yaml` | Nguồn duy nhất cho agent card |
| `render_cards.py` | Sinh mô tả từ template; `--ids`, `--shuffle-seed`, `--format text/json` |
| `check_cards.py` | Kiểm tra P1–P4; thoát mã 1 nếu lỗi (dùng được trong CI) |
| `workers.example.yaml` | Ví dụ định dạng config worker cho P1 |

## 11. Lịch sử thay đổi

| Ngày | Phiên bản | Thay đổi | Lý do |
|---|---|---|---|
| 2026-12-09 | v0.1 | Bản nháp đầu tiên | – |
| 2026-12-10 | v0.2 | Thêm ứng viên worker, prompt, agent card, quy tắc sửa card, kiểm tra P1–P6 | Chuẩn bị chạy ma trận ứng viên |
| 2026-12-10 | v0.3 | Chốt mục tiêu (a) và seed 2026; định lượng C2(ii) bằng `p ≥ 50%` kèm độ nhạy; bỏ ứng viên 14B; cùng GPU L4 | Quyết định của người dùng; tối ưu chi phí Modal mà không đổi phép đo |
| 2026-12-10 | v0.4 | Thêm mục 3.1 – định nghĩa 14 metric chọn pool; chi phí tổ hợp để phá hòa = M9 | Để chọn pool tái lập được và không mơ hồ khi cài đặt |
| 2026-12-10 | v0.5 | Bỏ `Mbpp/793` trước khi chia; dev/test = 100 / 277 trên 377 bài (vẫn sinh đủ 378 bài) | `Mbpp/793` có 0 test Plus nên `pass_plus` đúng với mọi code; thống nhất với protocol v7 |
| 2026-12-10 | v0.6 | Điền Ngày chốt 2026-12-09; chốt ngưỡng C2(ii) `p ≥ 50%`; người dùng duyệt pool {W_A, W_D, W_E, W_F} | Quyết định của người dùng sau khi xem báo cáo dev; ngưỡng p không làm đổi pool (cả 9 tổ hợp ngưỡng chọn cùng pool) |
