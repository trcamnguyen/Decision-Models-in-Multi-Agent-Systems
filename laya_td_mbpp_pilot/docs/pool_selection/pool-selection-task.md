# Nhiệm vụ cho Claude Code: Chạy ma trận ứng viên và chọn agent pool (trục MBPP+)

> **Phiên bản:** v1.2 · **Tài liệu gốc (bắt buộc đọc trước):** `pool-selection-criteria.md` (v0.6, metric ở mục 3.1).
> Khi tài liệu này và tài liệu gốc mâu thuẫn → **dừng lại và hỏi**, không tự chọn.
> **Nhánh làm việc:** `pool_selection` (tạo từ `laya_td_mbpp_pilot` @ `520b166`). **Không** sửa nhánh `mbpp_dynamic_routing`.

## 0. Mục tiêu

Chạy 6 ứng viên worker (mục 5 của tài liệu gốc) **một mình, một lần, greedy** trên toàn bộ 378 bài MBPP+, lập ma trận kết quả, rồi áp **đúng** các tiêu chí C1–C5 để chọn pool 3–4 worker **chỉ dựa trên tập dev**.

Bối cảnh: điều kiện chính của thí nghiệm là **mục tiêu (a)** – orchestrator chọn worker có khả năng giải đúng cao nhất; chi phí là chỉ số phụ. Nhiệm vụ này chỉ chọn pool, không chạy orchestrator.

Đầu ra cuối cùng là một báo cáo đề xuất pool. **Không** đóng băng pool khi người dùng chưa duyệt.

**Ngoài phạm vi:** chạy Jev/Laya/LLM-baseline, kiểm tra P5, ALFWorld, ToolMisuseBench, vòng sửa code (repair).

**Ưu tiên khi đánh đổi:** **độ chính xác của phép đo > chi phí Modal > tốc độ**. Mọi biện pháp tiết kiệm ở mục 3 đều không được làm thay đổi kết quả sinh hoặc chấm điểm.

## 1. Quy tắc bất biến

1. **Không đổi** tiêu chí, ngưỡng, prompt, agent card hay danh sách ứng viên. Nếu thấy cần đổi → dừng, giải thích, chờ người dùng quyết định.
2. **Bước chọn pool chỉ được đọc các dòng thuộc dev.** Mọi số liệu trên test chỉ tính ở Giai đoạn 6, sau khi người dùng duyệt pool.
3. **Không** đưa bất kỳ thông tin nào từ kết quả chạy vào `agent_cards.yaml`.
4. Sinh greedy: `temperature=0`, `seed=2026`, bf16, **không lượng tử hóa**. Cùng một phiên bản vLLM và cùng loại GPU (L4) cho mọi ứng viên; ghi lại phiên bản.
5. Mỗi worker được gọi **đúng 1 lần** cho mỗi bài. Không retry khi sai đáp án. Chỉ retry khi có **lỗi hạ tầng** (preemption, timeout, OOM, lỗi mạng), và ghi lại số lần retry.
6. **Dùng lại lớp worker, prompt và hàm trích xuất code của framework.** Nếu framework chưa có, thêm vào framework (không viết script riêng song song), để worker trong thí nghiệm này chính là worker orchestrator sẽ gọi sau này. Đường chạy batch (mục 3) phải gọi **cùng** hàm dựng prompt và trích xuất code đó.
7. Commit cục bộ sau mỗi giai đoạn, message rõ ràng. **Không push** khi người dùng chưa yêu cầu.

## 2. Tham số đã chốt

| Tham số | Giá trị |
|---|---|
| Dataset | EvalPlus MBPP+ v0.2.0, 378 bài |
| Tiêu chí pass chính | `pass_plus` (ghi cả `pass_base`); timeout theo mặc định của EvalPlus, ghi lại giá trị |
| Seed (mọi chỗ) | **`2026`**: chia dev/test, sinh, bootstrap, xáo thứ tự |
| Chia dev/test | 100 / 277 trên 377 bài (bỏ `Mbpp/793` trước khi chia vì bài này có 0 test Plus (pass với mọi code); bài này vẫn được sinh và ghi log nhưng không tính vào metric), ngẫu nhiên với seed 2026, lưu `split.json` (danh sách `task_id`; `Mbpp/793` ghi ở mục `excluded`) |
| `max_new_tokens` | 512 (`mbpp_direct_v1`), 1024 (`mbpp_plan_v1`). Không giảm |
| `max_model_len` | 4096 (prompt MBPP+ ngắn; nếu có prompt nào bị cắt → dừng và báo) |
| Chat template | `tokenizer.apply_chat_template` cho mọi model |
| Trích xuất code | khối ```` ```python ```` **cuối cùng**; không có → `extraction_failed`, tính là fail. Cài đặt bằng hàm **mới** `extract_last_python_block` trong framework (`slm_mas`); `extract_code` cũ của pilot giữ nguyên |
| Phiên bản sinh | vLLM `0.21.0` (giống pilot) cho mọi ứng viên; **ghim revision** (commit SHA trên Hugging Face) của cả 5 backbone |
| Chấm điểm | Function **Modal chỉ dùng CPU**, EvalPlus `0.3.1`, **cùng một image** cho mọi ứng viên và lần chạy lại W_B |
| Chi phí `c_w` (cho tiêu chí) | `size_b × (prompt_tokens + completion_tokens)`, `size_b` lấy từ `agent_cards.yaml` |
| Chi phí thực (đối chiếu) | GPU-giây của từng worker × đơn giá L4 (mục 3.7) |
| Đo nhiễu `ε` | Chạy W_B thêm 1 lần trên 100 bài dev (cách làm ở mục 3.3); `ε` = số bài dev có `pass_plus` khác nhau giữa 2 lần |
| Bootstrap | 10.000 lần lấy mẫu lại trên dev, seed 2026; tính lại cả Oracle lẫn BSW trong mỗi lần |
| Ngưỡng C1 | Gap ≥ 0,05 **và** cận dưới CI 95% của gap > `ε / 100` |
| Ngưỡng C2(ii) | worker rẻ nhất trong tổ hợp phủ ≥ **50%** `S_BSW` *(đã chốt 2026-12-09)* |
| Hòa ở bước 4 | `|gap_1 − gap_2| ≤ ε / 100` → phá hòa bằng chi phí oracle-rẻ-nhất (M9), rồi số worker |
| C5 – kNN | embedding `BAAI/bge-small-en-v1.5` trên trường `prompt`, **chạy trên CPU**; cosine; **k = 5 cố định, không tinh chỉnh**; leave-one-out trên dev |
| GPU | **L4 24GB** cho cả 6 ứng viên |
| Trần ngân sách Modal cho nhiệm vụ | **$10** *(mặc định; người dùng có thể đổi)*. Dừng khi chi phí thực tế chạm **80%** trần |

## 3. Yêu cầu tiết kiệm chi phí Modal (bắt buộc)

Mục đích: không trả tiền GPU cho những việc không cần GPU, và không trả hai lần cho cùng một việc. **Không** đánh đổi độ chính xác.

1. **Sinh batch offline.** Dùng `vllm.LLM(...).generate(prompts, sampling_params)` cho cả lô prompt. **Không** dựng server OpenAI-compatible và **không** gửi từng request một.
2. **Chia lô và ghi ngay.** Chia 378 prompt thành các lô khoảng 100, ghi log sau mỗi lô. Lý do: GPU trên Modal có thể bị preempt (thu hồi giữa chừng), và lô đã ghi thì không phải chạy lại. Khi chạy lại, bỏ qua cặp `(task_id, worker_id, run)` đã có trong log.
3. **Mỗi backbone chỉ nạp một lần.** W_B, W_C và lần chạy lại W_B (cùng `Qwen2.5-Coder-7B-Instruct`) chạy trong **cùng một container**, nạp model một lần.
   - Lần chạy lại W_B phải là **một lời gọi `generate` riêng**, với thứ tự 100 prompt dev **xáo trộn bằng seed 2026**. Thứ tự khác làm thành phần batch khác, nên lần chạy lại phản ánh đúng nhiễu suy luận. Nếu chạy lại y hệt lần đầu thì `ε` gần như chắc chắn bằng 0, tức đo thiếu nhiễu.
4. **Cache trọng số trên Modal Volume.** Đặt `HF_HOME` trỏ vào một Volume. **Tải trọng số bằng một function chỉ dùng CPU** trước khi chạy GPU, để không trả tiền GPU trong lúc chờ tải (mỗi model 7B khoảng 15GB).
5. **Chấm điểm EvalPlus trên CPU, tách khỏi GPU.** Container GPU chỉ sinh, ghi code ra Volume rồi kết thúc. Việc chấm điểm chạy trong một function Modal chỉ dùng CPU (đã chốt, không chấm trên máy cục bộ), dùng chung một image cho mọi ứng viên. Embedding cho C5 cũng chạy trên CPU.
6. **Không để container chạy không.**
   - Dùng `modal run` (app tạm thời) cho mọi job; không `modal deploy` endpoint.
   - Đặt `scaledown_window` ngắn cho các function GPU.
   - Sau mỗi giai đoạn, kiểm tra `modal app list` không còn app nào đang chạy và báo lại.
7. **Theo dõi chi phí.**
   - Ghi GPU-giây (wall time của function GPU, tính cả nạp model) cho từng backbone.
   - Nhân với đơn giá L4 trong config, **`0.000206 $/giây`** (đối chiếu trang pricing của Modal ngày 2026-12-10; mặc định cũ `0.000222`). CPU `0.0000131 $/core/giây`, RAM `0.00000222 $/GiB/giây`.
   - Cộng thêm chi phí CPU ước tính cho các bước chấm điểm.
8. **Không làm các "tiết kiệm" sau** (chúng làm sai phép đo): giảm `max_new_tokens`; dùng T4 hoặc GPU khác nhau giữa các ứng viên; lượng tử hóa; cắt bớt prompt; chạy ít bài hơn 378; bỏ lần chạy lại W_B.

## 4. Định dạng dữ liệu

**Log thô** – mỗi dòng một lần gọi, file `raw/{worker_id}[_rerun].jsonl`:

```json
{"task_id": "Mbpp/2", "split": "dev", "worker_id": "W_B", "model": "Qwen/Qwen2.5-Coder-7B-Instruct",
 "prompt_id": "mbpp_direct_v1", "run": 1, "raw_output": "...", "code": "...",
 "extraction_failed": false, "finish_reason": "stop", "pass_base": true, "pass_plus": true,
 "error_type": null, "prompt_tokens": 210, "completion_tokens": 95, "infra_retries": 0,
 "batch_id": 1, "vllm_version": "x.y.z", "gpu": "L4", "timestamp": "..."}
```

- `pass_base` / `pass_plus` được điền ở bước chấm điểm trên CPU.
- `finish_reason == "length"` nghĩa là output bị cắt ở `max_new_tokens`. Đếm tỉ lệ này cho từng ứng viên.
- **GPU-giây** ghi theo từng backbone vào `cost_log.json`, không theo từng bài.

**Ma trận** – `matrix.csv`: mỗi hàng một `task_id`, có cột `split`, rồi mỗi worker 3 cột: `{w}_pass_plus`, `{w}_pass_base`, `{w}_cost`.

## 5. Các giai đoạn

### Giai đoạn 0 – Khảo sát và lập kế hoạch → ⏸ **Dừng, chờ duyệt**

- Đọc `pool-selection-criteria.md`, `agent_cards.yaml`, `render_cards.py`, `check_cards.py`.
- Khảo sát repo: worker được khai báo ở đâu, prompt nằm ở đâu, hiện đang gọi vLLM trên Modal theo cách nào, cách chấm EvalPlus, chỗ ghi log.
- Đối chiếu đơn giá L4 với trang pricing của Modal.
- Báo cáo ngắn gồm:
  - (a) ánh xạ từ yêu cầu sang file/hàm trong repo;
  - (b) những gì cần thêm hoặc sửa, **đặc biệt** việc chuyển sang sinh batch offline mà vẫn dùng chung hàm dựng prompt và trích xuất code;
  - (c) chỗ đặt các file mới (đề xuất `docs/pool_selection/` cho tài liệu và YAML, `experiments/pool_selection/` cho code và dữ liệu);
  - (d) mọi điểm mâu thuẫn hoặc chưa rõ.

### Giai đoạn 1 – Chuẩn bị (không dùng GPU)

1. Chép 4 file tài liệu và script vào repo.
2. Thêm 6 worker W_A…W_F vào config của framework, đúng `model` và `prompt_id` như trong `agent_cards.yaml`.
3. Thêm 2 prompt `mbpp_direct_v1` và `mbpp_plan_v1` **đúng nguyên văn** mục 6 của tài liệu gốc. System prompt: `You are a Python programmer.`
4. Sửa hàm `load_workers()` trong `check_cards.py` cho khớp định dạng config của repo, rồi chạy:
   `python check_cards.py agent_cards.yaml --workers <config thật>` → **phải ĐẠT**.
5. Tạo `split.json` với seed 2026.
6. Kiểm tra trường `prompt` của MBPP+ có chứa ví dụ `assert` hay không. Nếu **không** → dừng, báo người dùng.
7. Kiểm tra quyền truy cập `meta-llama/Llama-3.1-8B-Instruct` (model gated, cần `HF_TOKEN` trong Modal secret). Nếu chưa có quyền → báo người dùng, tiếp tục với 5 ứng viên còn lại.
8. Tạo Modal Volume và **tải trọng số 5 backbone bằng function chỉ dùng CPU** (mục 3.4).
9. Viết function chấm điểm EvalPlus chạy trên CPU (mục 3.5). Kiểm tra nó với lời giải tham chiếu (canonical solution) của 5 bài: phải pass hết.

### Giai đoạn 2 – Chạy thử (smoke test) → ⏸ **Dừng, chờ duyệt**

- Chạy 5 bài dev cố định × 6 ứng viên, đúng đường chạy batch sẽ dùng ở Giai đoạn 3.
- Kiểm tra: chat template, trích xuất code, `finish_reason`, chấm `pass_base`/`pass_plus`, đủ trường log, chạy tiếp được sau khi ngắt (giả lập bằng cách dừng giữa chừng rồi chạy lại).
- In 1 ví dụ `raw_output` → `code` cho mỗi ứng viên.
- Báo cáo:
  - GPU-giây thực tế của từng backbone, tách phần nạp model và phần sinh;
  - **ước tính chi phí Giai đoạn 3**, so với trần ngân sách;
  - xác nhận `modal app list` trống.

### Giai đoạn 3 – Chạy đủ ma trận

- 378 bài × 6 ứng viên, cùng lần chạy lại W_B trên 100 bài dev (mục 3.3). Thứ tự gợi ý: mỗi backbone một container, lần lượt.
- Sau mỗi backbone: ghi chi phí tích lũy. Dừng ngay nếu chạm 80% trần ngân sách.
- Chấm điểm toàn bộ trên CPU.
- Áp **bước 1** của tài liệu gốc: ứng viên nào có tỉ lệ `extraction_failed` > 10% → báo nguyên nhân và đề xuất sửa, **chờ duyệt** trước khi chạy lại ứng viên đó. Không tự sửa prompt.
- Báo cáo tỉ lệ `finish_reason == "length"` của từng ứng viên. Nếu > 5% → nêu trong báo cáo, **không** tự tăng `max_new_tokens`.
- Xuất `matrix.csv`, `cost_log.json`.

### Giai đoạn 4 – Phân tích và chọn pool (chỉ dev, không dùng GPU)

Viết `select_pool.py`: đọc `matrix.csv`, **lọc `split == "dev"` ngay khi nạp dữ liệu**, rồi tính **đúng định nghĩa M1–M14 ở mục 3.1 của tài liệu gốc** (mỗi metric một hàm, tên hàm ghi kèm mã M#):

1. **Mô tả từng worker:** accuracy (plus và base), tỉ lệ `extraction_failed`, tỉ lệ bị cắt, tổng chi phí `c_w`, GPU-giây; `ε`.
2. **Bước 2 – Loại worker bị trội:** loại `A` nếu ∃ `B`: `S_A ⊆ S_B` và `c_A ≥ c_B`.
3. **Bước 3 – Liệt kê toàn bộ** tổ hợp 3–4 worker từ các worker còn lại.
4. **Với mỗi tổ hợp:** BSW, Oracle, Gap, CI 95% bằng bootstrap, số bài chỉ một worker giải được *(tính trong nội bộ tổ hợp)*, độ phủ `p` của worker rẻ nhất, tiềm năng tiết kiệm của oracle-rẻ-nhất so với "luôn dùng BSW", và việc thỏa hay không C1, C2, C3.
   - **C2** trong tổ hợp: mỗi worker phải thỏa (i) có số bài chỉ-mình-nó-giải > `ε`, **hoặc** (ii) là worker rẻ nhất trong tổ hợp và `p ≥ 50%`, với `p = |S_rẻ ∩ S_BSW| / |S_BSW|`.
   - **C3:** có ít nhất 1 worker với `size_b ≤ 3` và 1 worker với `size_b ≥ 7`.
5. **Bước 4 – Chọn:** trong các tổ hợp thỏa C1, C2, C3, chọn tổ hợp có gap lớn nhất. Hòa → chọn chi phí oracle-rẻ-nhất (M9) thấp hơn → rồi chọn ít worker hơn.
6. **Bước 5 – C5:** router kNN (k = 5, LOO trên dev). Với mỗi bài, chọn worker có tỉ lệ giải đúng cao nhất trong 5 láng giềng (hòa → worker rẻ hơn). So accuracy với BSW và với random (kỳ vọng). **Chỉ báo cáo, không dùng để loại.**
7. **Bước 6 – Nếu không tổ hợp nào thỏa C1:** với các tổ hợp thỏa C2 và C3, báo cáo tiềm năng tiết kiệm của oracle-rẻ-nhất, rồi **dừng**. Không tự chuyển hướng thí nghiệm.
8. **Phân tích độ nhạy** (tính lại trên dev, không tốn GPU):
   - ngưỡng gap C1: 0,03 / 0,05 / 0,07;
   - ngưỡng `p` C2(ii): 30% / 50% / 70%.

   Với mỗi tổ hợp ngưỡng, báo cáo tổ hợp được chọn.
9. **Phân tích theo cặp đối chứng** (mục 5 của tài liệu gốc): với mỗi cặp, đếm số bài chỉ một bên giải được, để biết trục nào tạo ra bù trừ.

### Giai đoạn 5 – Báo cáo → ⏸ **Dừng, chờ duyệt**

Viết `pool_selection_report.md` (dưới 2 trang), gồm:

- Bảng từng worker trên dev.
- Bảng top 10 tổ hợp: Gap, CI, C1/C2/C3, `p`, tiềm năng tiết kiệm, chi phí.
- Tổ hợp được đề xuất và lý do, dẫn đúng tiêu chí.
- Kết quả C5, `ε`, độ nhạy ngưỡng, phân tích cặp đối chứng.
- Chi phí Modal thực tế, chia theo GPU (nạp model / sinh) và CPU.
- Mọi sai lệch so với kế hoạch.

**Không** ghi số liệu test vào báo cáo này.

### Giai đoạn 6 – Đóng băng và đánh giá test *(chỉ khi người dùng duyệt pool; không dùng GPU)*

1. Ghi `pool_frozen.yaml`: danh sách worker, phiên bản `agent_cards.yaml`, commit hash, thời điểm, người duyệt.
2. Chạy `evaluate_pool_on_test.py`. Script này **từ chối chạy** nếu chưa có `pool_frozen.yaml`. Nó tính BSW, Oracle, Gap và CI trên 277 bài test từ `matrix.csv` đã có; không cần sinh lại.
3. Thêm một mục "Kết quả trên test" vào báo cáo, có so sánh với gap trên dev (winner's curse).

## 6. Khi nào phải dừng và hỏi

- Mâu thuẫn giữa tài liệu này, tài liệu gốc và repo.
- `check_cards.py` không đạt.
- Trường `prompt` của MBPP+ không có ví dụ `assert`, hoặc có prompt nào dài hơn `max_model_len`.
- Model không tải được, không có quyền truy cập, hoặc OOM trên L4.
- Chi phí ước tính vượt trần, hoặc chi phí thực tế chạm 80% trần.
- Tỉ lệ `extraction_failed` > 10% ở bất kỳ ứng viên nào.
- Không tổ hợp nào thỏa C1.
- Mọi tình huống cần đổi tham số đã chốt, kể cả để tiết kiệm chi phí.

## 7. Đầu ra cần có

| Tệp | Giai đoạn |
|---|---|
| Báo cáo khảo sát repo, đối chiếu đơn giá (trong chat) | 0 |
| Config worker, prompt, `split.json`, kết quả `check_cards.py`, Volume đã có trọng số, function chấm điểm CPU | 1 |
| Báo cáo smoke test, GPU-giây, ước tính chi phí | 2 |
| `raw/*.jsonl`, `matrix.csv`, `cost_log.json` | 3 |
| `select_pool.py`, kết quả phân tích (CSV/JSON) | 4 |
| `pool_selection_report.md` | 5 |
| `pool_frozen.yaml`, `evaluate_pool_on_test.py`, mục kết quả test | 6 |

## 8. Định nghĩa "xong"

Nhiệm vụ coi như xong khi đạt đủ các điều kiện sau:

- Ma trận đủ 378 bài × 6 ứng viên (hoặc 5, nếu Llama không truy cập được và người dùng đã đồng ý), cộng lần chạy lại W_B; mọi trường hợp `infra_retries > 0` có giải thích.
- `select_pool.py` chạy lại ra **cùng kết quả**: seed 2026 ở mọi bước ngẫu nhiên.
- Báo cáo dẫn chiếu được từng quyết định về đúng tiêu chí C1–C5 và bước 1–6 của tài liệu gốc.
- Không có số liệu test nào được dùng trước Giai đoạn 6.
- Chi phí Modal thực tế nằm trong trần, và `modal app list` không còn app nào đang chạy.

## 9. Trạng thái các quyết định

- [x] Mục tiêu (a) là điều kiện chính
- [x] Seed 2026
- [x] Trần ngân sách: $10 (mặc định, người dùng có thể đổi trước khi chạy)
- [x] Ngưỡng `p ≥ 50%` cho C2(ii) – người dùng chốt; vẫn báo cáo độ nhạy 30/50/70%
- [x] Ngày chốt trong `pool-selection-criteria.md`: 2026-12-09
- [x] Người dùng duyệt pool {W_A, W_D, W_E, W_F} (2026-12-10) → Giai đoạn 6
- [x] Nhánh làm việc `pool_selection`, tạo từ `laya_td_mbpp_pilot`
- [x] Bỏ `Mbpp/793` trước khi chia: dev/test = 100 / 277 trên 377 bài (cách A); vẫn sinh đủ 378 bài
- [x] Phá hòa ở bước 4 bằng M9 (theo `pool-selection-criteria.md` v0.4 trở đi)
- [x] Trích xuất code bằng hàm mới `extract_last_python_block` trong framework
- [x] vLLM 0.21.0, ghim revision cả 5 backbone
- [x] Chấm điểm EvalPlus bằng function Modal chỉ dùng CPU
- [x] Đơn giá L4 `0.000206 $/giây`

## 10. Lịch sử thay đổi

| Ngày | Phiên bản | Thay đổi |
|---|---|---|
| 2026-12-10 | v1.0 | Bản đầu tiên |
| 2026-12-10 | v1.1 | Nhánh `pool_selection`; dev/test 100/277 (bỏ `Mbpp/793`); chấm điểm trên Modal CPU; hàm `extract_last_python_block`; vLLM 0.21.0 + ghim revision; đơn giá L4 0.000206 $/giây; tài liệu gốc v0.5 |
| 2026-12-10 | v1.2 | Chốt ngưỡng C2(ii) `p ≥ 50%`; Ngày chốt 2026-12-09; duyệt pool {W_A, W_D, W_E, W_F}; tài liệu gốc v0.6 |
