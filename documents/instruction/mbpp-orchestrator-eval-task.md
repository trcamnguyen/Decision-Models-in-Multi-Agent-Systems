# Task: Đánh giá orchestrator trên MBPP+ — Mốc dưới/trên và Tầng A

Phiên bản: v1.0 · 11/12/2026
Người đọc: Claude Code
Tài liệu liên quan trong repo: `pool-selection-criteria.md` (v0.6), `pool-selection-task.md` (v1.2), `pool_selection_report.md`, `pool_frozen.yaml`

---

## 1. Mục tiêu

Đo chất lượng quyết định của các orchestrator (router) khi chọn **một** worker cho mỗi bài MBPP+, trên pool đã đóng băng {W_A, W_D, W_E, W_F}.

Phạm vi của task này:
- **Mốc dưới/trên (B0–B6):** tính từ ma trận kết quả có sẵn, không gọi model.
- **Tầng A (A1–A9):** chạy từng router trên cùng một đầu vào, ghi quyết định, rồi tra ma trận để biết đúng/sai.

Ngoài phạm vi (task sau): Tầng B (DM-router, cascade, router học), đổi pool, câu hỏi phụ yes/no theo từng worker, ALFWorld, ToolMisuseBench.

Câu hỏi mỗi nhóm cấu hình phải trả lời:
- B0–B6: sàn, trần và các mốc so sánh cho router.
- A1–A3 (decision model mở): các decision model mở khác nhau thế nào (RQ1).
- A4–A5 (decision model đóng): khoảng cách giữa mở và đóng.
- A6, A7 (generative có ràng buộc đầu ra): lợi thế của decision model đến từ việc được huấn luyện để ra quyết định hay chỉ từ đầu ra tập đóng (RQ2). Cặp A3 ↔ A7 dùng chung base model.
- A8 (generative free-form): chi phí và lỗi định dạng của cách dùng phổ biến.
- A9 (tùy chọn): khoảng cách tới LLM có suy luận.

---

## 2. Nguyên tắc bất biến

Không được vi phạm. Nếu code hiện tại hoặc một ràng buộc kỹ thuật buộc phải làm khác, **dừng lại và hỏi** trước khi làm.

1. **Không đổi pool, ma trận, tập chia dev/test hay agent card nội dung.** Chỉ được sửa card ở lỗi giao diện (tên, định dạng, parse), như quy định trong tiêu chí chọn pool.
2. **Không chạy lại worker** để chấm, trừ bước kiểm chứng 30 bài (mục 5, Giai đoạn 5). Kết quả của router = tra `matrix.csv` theo (bài, worker được chọn). Việc này hợp lệ vì ε = 0.
3. **Tập test chỉ được dùng sau khi đóng băng** (Giai đoạn 4). Mọi lựa chọn (prompt, cách đặt card, sửa adapter) làm trên dev.
4. **Biến độc lập duy nhất là router.** Mọi router nhận cùng một đoạn text đầu vào, cùng câu hỏi, cùng tập phương án theo cùng thứ tự.
5. **Không retry khi đầu ra không hợp lệ.** Đầu ra không parse được, thiếu phương án, refusal → tính là sai, ghi `error_type`. Chỉ được retry lỗi vận chuyển (HTTP 429/5xx, timeout mạng), tối đa 3 lần với backoff, và log số lần retry.
6. **Tất định:** temperature 0 với mọi router sinh văn bản, seed 2026 cho mọi bước ngẫu nhiên.
7. **Ghim phiên bản mọi thứ:** model ID, revision/hash, phiên bản package, provider (OpenRouter), ngày gọi API. Không dùng alias kiểu `latest`.
8. **Log toàn bộ phân phối xác suất** trên 4 phương án cho mọi router có xác suất.
9. **Bí mật:** API key đọc từ biến môi trường hoặc Modal Secret. Không ghi key vào code, log hay commit.
10. **Ngân sách:** OpenRouter ≤ 5 USD, OpenAI ≤ 5 USD, Modal ≤ 5 USD cho toàn bộ task. Ước tính chi phí trước mỗi lượt chạy lớn; nếu ước tính vượt 50% trần còn lại thì dừng và hỏi.

---

## 3. Cấu hình cần chạy

### 3.1. Mốc (không gọi model)

Tính trên cả dev (100 bài) và test (277 bài) từ `matrix.csv` và `cost_log.json`.

| ID | Mốc | Định nghĩa |
|---|---|---|
| B0 | Random trong pool | Kỳ vọng chính xác: mỗi bài = tỉ lệ worker trong pool giải được. Không mô phỏng |
| B1 | Single-agent chọn trên dev | W_E (BSW trên dev). Đây cũng là static workflow |
| B2 | Single-agent tốt nhất trên test | W_D. **Mốc so sánh chính** |
| B3 | Single-agent tốt nhất toàn cục | W_B (ngoài pool). Chỉ mô tả |
| B4 | Luôn chọn worker rẻ nhất | W_A |
| B5 | Oracle | Bài được tính đúng nếu ít nhất một worker trong pool giải được |
| B6 | Oracle rẻ nhất | Như B5, chọn worker đúng có chi phí thấp nhất (M9) |

Kiểm tra chéo: B0, B2, B5 trên test phải khớp `results/test_eval.json` (0,654 / 0,718 / 0,834). Không khớp thì dừng và báo cáo.

### 3.2. Tầng A (router chạy thật)

| ID | Router | Truy cập | Cách lấy quyết định | Ưu tiên |
|---|---|---|---|---|
| A1 | Laya, checkpoint `laya-typed-decisions` (repo `convaiinnovations/laya`) | Local, CPU | Câu hỏi `choice`, argmax | P1 |
| A2 | Drex v1.5 | Hosted (`drex.nace.ai`) hoặc tự host trên Modal L4: **xem mục 6** | `choice`, argmax | P1 |
| A3 | `perplexity/pplx-decider-v1.1-27b` | OpenRouter | `choice`, argmax | P1 |
| A4 | `typesafe/jev-1.14` | OpenRouter | `choice`, argmax | P1 |
| A5 | `gpt-6-luna` qua `POST /v1/decisions` | OpenAI | `choice`, argmax | P2 |
| A6 | `Qwen/Qwen2.5-7B-Instruct` (revision đã ghim trong repo) | vLLM trên Modal L4 | Constrained: log-prob chuẩn hóa trên 4 ID phương án | P1 |
| A7 | Qwen3.8-27B, **tắt reasoning** | OpenRouter, ghim một provider, tắt fallback | Constrained: log-prob trên 4 ID; nếu provider không trả logprob thì JSON schema enum (ghi rõ đã dùng cách nào) | P1 |
| A8 | `Qwen/Qwen2.5-7B-Instruct` | vLLM trên Modal L4 | Free-form: sinh text rồi parse; không parse được thì tính sai | P1 |
| A9 | LLM có suy luận (chưa chốt model) | – | JSON enum | Tùy chọn, **chưa làm** |

Thứ tự làm: P1 trước, P2 sau. A9 không làm trong task này.

Với A6, A7: xác suất phải lấy được cho cả 4 phương án. Nếu ID phương án nhiều token, dùng cách tính xác suất chuỗi hợp lý và ghi lại cách đã dùng.

---

## 4. Đầu vào router

Mọi router nhận **cùng một state** và **cùng một câu hỏi**. Adapter chỉ đổi định dạng gọi.

- **State:** đề bài MBPP+ (như worker nhận) + 4 agent card sinh từ `agent_cards.yaml` (template `t1`). Không thêm thông tin nào khác, đặc biệt không thêm gì rút ra từ kết quả chạy.
- **Câu hỏi chính:** một câu hỏi `choice`, nội dung tương đương "Which worker is most likely to solve this task correctly?"; phương án là W_A, W_D, W_E, W_F theo thứ tự cố định.
- **Ngân sách token:** 1.024 token đo bằng tokenizer của Laya typed-decisions, áp dụng chung cho mọi router.
- **Vị trí agent card (luật chốt trước):** đặt card trong phần mô tả phương án (`criteria`/`description`) nếu toàn bộ 4 card vừa ngân sách phương án của Laya typed-decisions mà không bị cắt trên **mọi** bài; nếu không thì đặt card trong state. Một cách đặt dùng cho mọi router.
- **Router sinh văn bản (A6–A8):** prompt gồm đúng state và câu hỏi trên, cộng một dòng yêu cầu chỉ trả ID worker. Không cho CoT.
- **Hai adapter:** một adapter System One (Jev, Drex, PPLX, Laya: `state` + `questions` có tên, kiểu `choice`) và một adapter OpenAI Decisions (Luna: `input` + `questions`, `choices` gồm `value`/`description`).

Đầu ra mỗi router phải chuẩn hóa về cùng một dạng: worker được chọn, phân phối xác suất (nếu có), confidence (nếu có), `error_type`, token vào/ra, chi phí USD (nếu API trả), độ trễ.

---

## 5. Các giai đoạn

Sau mỗi giai đoạn có ghi **[Dừng]**, viết báo cáo ngắn và chờ người duyệt trước khi sang giai đoạn sau.

### Giai đoạn 0 — Khảo sát và kế hoạch [Dừng]
- Đọc repo: tìm ma trận, cost log, chia dev/test, agent card, các adapter router đã có (nhánh `laya_td_mbpp_pilot` có pilot Laya). Xác định nhánh làm việc: kết quả chọn pool đang ở `pool_selection`. Đề xuất tạo nhánh mới từ nhánh chứa `pool_frozen.yaml`.
- Báo cáo: những gì tái dùng được, những gì cần viết mới, cấu trúc thư mục đề xuất, ước tính chi phí từng router.

### Giai đoạn 1 — Mốc B0–B6
- Tính mọi mốc trên dev và test, kiểm tra chéo như mục 3.1.

### Giai đoạn 2 — Đầu vào và adapter [Dừng]
- Đo độ dài token (tokenizer Laya) của state và của mô tả phương án trên cả 377 bài; áp luật vị trí card ở mục 4; báo cáo phân bố độ dài, số bài bị cắt (nếu có) và cách đặt card được chọn.
- Viết config ghim phiên bản cho mọi router (ví dụ `configs/orchestrators.yaml`).
- Viết adapter, chuẩn hóa đầu ra.
- Smoke test từng router trên 2 bài dev: lưu request/response mẫu làm fixture; xác nhận lấy được xác suất cả 4 phương án; ghi chi phí và độ trễ một lần gọi; gọi lại 3 lần để kiểm tra tính tất định.
- A7: kiểm tra provider được ghim có trả logprob không, và reasoning đã tắt thật chưa (không có token suy luận trong usage).
- Kiểm tra `cost_log.json` có token theo từng bài; lập bảng giá tham chiếu; đo tốc độ prefill/decode của 4 worker (mục 6A).

### Giai đoạn 3 — Chạy trên dev [Dừng]
- Chạy mọi router P1 (rồi P2) trên 100 bài dev.
- Kiểm tra thứ tự phương án: 20 bài dev × 4 hoán vị vòng của thứ tự phương án, cho A1–A8; đo tỉ lệ quyết định bị đổi.
- Báo cáo metric dev (mục 6) và mọi bất thường: router suy biến (một worker chiếm ≥ 90% lựa chọn), tỉ lệ lỗi cao, xác suất bằng nhau.
- Chỉ ở giai đoạn này được sửa adapter hoặc lỗi giao diện; mọi sửa đổi ghi vào changelog.

### Giai đoạn 4 — Đóng băng
- Sau khi người duyệt đồng ý: commit và gắn tag cho config, prompt, adapter, cách đặt card. Ghi hash commit vào báo cáo.

### Giai đoạn 5 — Chạy trên test và kiểm chứng
- Chạy mọi router trên 277 bài test.
- Kiểm chứng tra ma trận: chọn ngẫu nhiên 30 bài test (seed 2026); với mỗi router P1, chạy thật worker được chọn và chấm bằng EvalPlus; yêu cầu khớp 30/30 với kết quả tra ma trận. Không khớp thì dừng và báo cáo.
- Kiểm tra tất định: chạy lại 30 bài đó cho mọi router; báo cáo số quyết định bị đổi.
- Trong lúc chạy thật 30 bài, đo độ trễ thật của worker để kiểm chứng ước lượng (mục 6A).

### Giai đoạn 6 — Phân tích và báo cáo
- Tính metric (mục 6) và thống kê (mục 7) trên test; dev chỉ báo cáo phụ.
- Viết báo cáo `orchestrator_eval_report.md`.

---

## 6. Metric

Tính cho mọi cấu hình B0–B6 và A1–A8 (cột không áp dụng để trống).

**Kết quả**
- pass@1 của hệ (kết cục chính).
- G = (Acc − Acc_W_D) / (Oracle − Acc_W_D).
- GapClosed = (Acc − Acc_Random) / (Oracle − Acc_Random).
- Regret = Oracle − Acc.

**Chất lượng quyết định**
- Chia bài thành 3 loại: mọi worker giải được, không worker nào giải được, bài phân biệt. Báo cáo số bài mỗi loại và accuracy trên bài phân biệt.
- Số bài cứu được / làm hỏng so với luôn chọn W_D.
- Phân bố lựa chọn và entropy; cờ suy biến nếu một worker chiếm ≥ 90%.
- Cohen's κ giữa từng cặp router.

**Hiệu quả (chỉ số phụ)**
- Token, chi phí và độ trễ theo mục 6A.

**Độ tin cậy**
- Tỉ lệ lỗi theo `error_type`, số lần retry vận chuyển.
- Tỉ lệ quyết định bị đổi khi hoán vị thứ tự phương án (Giai đoạn 3).
- Độ tất định (Giai đoạn 5).
- Với router có xác suất: ECE và biểu đồ reliability của xác suất phương án được chọn so với việc worker đó giải đúng.

---

## 6A. Chi phí (token) và độ trễ

Mục tiêu: so sánh lượng token và chi phí của từng phương pháp, tách phần router và phần worker, chỉ từ log và `cost_log.json`, không phải chạy lại. Kết luận về chi phí chỉ được đưa ra khi nó đứng vững qua cả ba cách đo ở mục dưới.

**Giới hạn phải ghi trong báo cáo:** trên MBPP+, router chỉ được gọi một lần và đầu ra chỉ là một nhãn, nên chi phí hệ gần như toàn bộ là chi phí worker. Chênh lệch chi phí giữa các phương pháp vì vậy phản ánh **worker mà router chọn**, không phản ánh hiệu quả chi phí của chính router. Báo cáo tỉ lệ chi phí router trong tổng, nhưng không kết luận về hiệu quả chi phí của router; việc đó dành cho các dataset nhiều bước.

### Nguồn token

**Worker** (lấy từ `cost_log.json`, không chạy lại). Trước tiên kiểm tra file có token vào/ra **theo từng bài** cho từng worker. Nếu chỉ có tổng, dừng và báo cáo kèm đề xuất cách lấy lại.

| Cấu hình | Token worker của mỗi bài |
|---|---|
| A1–A8 | Token của worker mà router chọn ở bài đó (quyết định không hợp lệ: ghi 0 token worker và đánh dấu) |
| B1, B2, B3, B4 | Token của W_E, W_D, W_B, W_A ở bài đó |
| B0 | Trung bình token của 4 worker trong pool ở bài đó |
| B6 | Token của worker rẻ nhất (theo M8) trong số worker giải đúng; nếu không worker nào đúng thì lấy W_A |
| B5 | Không báo cáo token (chỉ accuracy); phiên bản có chi phí của oracle là B6 |

**Router.** Laya: đếm bằng tokenizer của checkpoint. Router qua API: lấy `usage` do API trả. Router chạy bằng vLLM: lấy `usage` của vLLM. A7: kiểm tra không có token suy luận. Các mốc B0–B6 có token router bằng 0.

Vì mỗi model có tokenizer riêng, ghi thêm số token **đầu vào router** đếm bằng một tokenizer chung (tokenizer Laya) để so lượng đầu vào giữa các router. Jev và Luna không công bố tokenizer: chỉ có số do API báo, ghi chú trong bảng.

### Ba cách đo chi phí

Mỗi cách là một cách vận hành hóa (operationalization) khác nhau của "chi phí"; không cách nào hoàn hảo, nên dùng cả ba và kiểm tra kết luận có giữ nguyên không.

- **(a) Token thô.** Báo cáo **tách** token vào và token ra; tổng token chỉ để tham khảo, không phải chỉ số chính.
- **(b) Proxy tính toán (M8).** size_b × token, tính riêng cho phần vào và phần ra, rồi cộng thành M8 của router, của worker và của hệ. size_b lấy từ số tham số công bố (Laya 0,421; PPLX 27; Drex v1.5 ghi theo model card; Qwen3.8-27B 27; worker theo `agent_cards.yaml`). Jev và Luna không công bố kích thước: để trống và ghi chú.
- **(c) Giá tham chiếu.** Quy đổi token vào/ra của mọi model theo một **bảng giá tham chiếu ghim ngày** (`configs/pricing.yaml`, có ngày tra cứu và link nguồn): model qua API dùng giá niêm yết của nó; model mở (kể cả các worker) dùng giá công khai trên OpenRouter nếu có. Model không có giá công khai: không tự chọn giá thay thế; đề xuất cách xử lý và chờ duyệt. Laya chạy local, không có giá thị trường: để trống và báo riêng.

**Kiểm tra độ vững:** xếp hạng các cấu hình theo chi phí hệ ở từng cách đo (a, b, c) và tính Kendall τ giữa các xếp hạng. Báo cáo rõ cấu hình nào đổi thứ hạng giữa các cách đo.

### Bảng so sánh theo phương pháp (bắt buộc trong báo cáo, cho dev và test)

Mỗi dòng một cấu hình (B0–B4, B6, A1–A8). Các cột:

| Nhóm | Cột |
|---|---|
| Kết quả | pass@1 |
| Token router | Token vào, token ra: trung bình và trung vị mỗi bài |
| Token worker | Token vào, token ra: trung bình và trung vị mỗi bài |
| Cơ cấu | Tỉ lệ token router trong tổng token hệ |
| Chi phí hệ | (a) tổng token, (b) M8, (c) giá tham chiếu: trung bình mỗi bài |
| So với mốc | Chi phí hệ theo (a), (b), (c) chia cho giá trị của B2 (luôn chọn W_D) |
| Hiệu quả | Token hệ và M8 hệ trên mỗi bài giải đúng |

Hai biểu đồ: pass@1 theo M8 hệ, có thanh CI ở cả hai trục (đường Pareto); và cột chồng token router + token worker cho từng cấu hình.

### Thống kê cho chi phí

- Chênh lệch chi phí so với B2: bootstrap cặp theo bài (10.000 lần, seed 2026), báo cáo cả trung bình và trung vị vì phân phối token lệch.
- Chỉ số "trên mỗi bài giải đúng" tính bằng **tỉ số của tổng** (tổng chi phí / tổng số bài đúng), không lấy trung bình của tỉ số từng bài. CI bằng bootstrap trên chính tỉ số đó.
- Đường Pareto: chỉ ghi cấu hình X **trội hơn** Y khi CI của chênh lệch cho thấy X tốt hơn ở ít nhất một trục và không kém hơn ở trục còn lại. Các cặp còn lại ghi là "chưa phân định".

### Độ trễ

**Router:** đo phía client cho từng lần gọi, sau khi đã làm nóng; không tính thời gian chờ hàng đợi và cold start. Báo cáo tách nhóm chạy local và nhóm qua API (độ trễ API gồm cả mạng). Ghi thông số máy chạy Laya.

**Worker:** kết quả worker đến từ chạy batch offline nên không có độ trễ từng bài. Dùng ước lượng có kiểm chứng:
1. (Giai đoạn 2) Với từng worker, đo tốc độ prefill và tốc độ decode trên L4, cùng cấu hình vLLM với lần sinh gốc, bằng một lượt hiệu chỉnh ngắn.
2. Ước lượng độ trễ worker = token vào / tốc độ prefill + token ra / tốc độ decode.
3. (Giai đoạn 5) Khi chạy thật 30 bài kiểm chứng, đo độ trễ thật của từng cặp (bài, worker) đã gặp, mỗi request gửi riêng sau khi làm nóng, và so với ước lượng.
4. Nếu sai số tương đối trung vị ≤ 15%, dùng ước lượng cho mọi bài và ghi là "ước lượng đã kiểm chứng". Nếu không, dừng và báo cáo.

**Đầu cuối** = độ trễ router + độ trễ worker (ước lượng). Báo cáo trung vị và p90 cho từng cấu hình.

### Chi phí cố định và sổ chi tiêu

- Thời gian nạp model, cold start và GPU chạy không nằm ngoài chi phí mỗi quyết định. Ghi giả định: các chi phí này được chia đều khi hệ vận hành lâu dài.
- **Sổ chi tiêu USD** (chỉ để quản lý ngân sách, không phải metric): tổng tiền thật theo từng giai đoạn và từng nguồn (OpenRouter, OpenAI, Nace.AI, Modal). Modal = GPU-giây và CPU-giây × đơn giá ghim; API = số tiền API báo, hoặc token × bảng giá nếu API không báo.

---

## 7. Thống kê

- CI 95% bằng bootstrap cặp theo bài, 10.000 lần, seed 2026; mọi metric tính trên cùng mẫu lặp.
- Kiểm định xác nhận (McNemar chính xác, theo bài):
  1. A1 so với B2
  2. A2 so với B2
  3. A3 so với B2
  4. A3 so với A7
  Họ kiểm định đầy đủ có thêm một so sánh của Tầng B (làm sau), nên ở task này **báo cáo p chưa hiệu chỉnh** và ghi rõ hiệu chỉnh Holm sẽ áp trên cả họ khi có Tầng B.
- Mọi so sánh khác là khám phá: báo cáo Δ pass@1, số bài cứu/làm hỏng và CI, không gắn p-value.
- Trước khi chạy test, báo cáo số bài phân biệt trên test. Không diễn giải p > 0,05 là "tương đương".

---

## 8. Đầu ra

- Config ghim phiên bản cho mọi router.
- Log theo schema có thể mở rộng sang dataset nhiều bước (mục M11 của "Khung thực nghiệm chung"): MBPP+ là trường hợp một bước, nên mỗi episode có đúng một bản ghi bước.
- Log quyết định từng router, mỗi dòng một bài: id bài, split, router, phương án được chọn, phân phối xác suất, confidence, `error_type`, số retry, token, USD, độ trễ, hash của đoạn text đầu vào, phiên bản model, thời điểm gọi.
- Fixture request/response mẫu của từng router.
- Bảng token và chi phí theo bài (mục 6A) cho dev và test; bảng so sánh theo phương pháp; bảng giá tham chiếu ghim ngày.
- Số liệu hiệu chỉnh tốc độ prefill/decode của từng worker và kết quả kiểm chứng ước lượng độ trễ.
- Sổ chi tiêu thí nghiệm: tổng tiền theo giai đoạn và theo nguồn.
- Bảng metric (CSV) cho dev và test.
- Báo cáo `orchestrator_eval_report.md`: bảng kết quả chính trên test, mốc, kiểm định, phân tích độ nhạy thứ tự, chi phí thực đã tiêu (API và Modal), mọi sai khác so với tài liệu này.
- Changelog các sửa đổi trên dev.

---

## 9. Việc người dùng quyết định (không tự quyết)

- **Drex (A2):** gọi `GET /v1/models` của API hosted. Nếu có ID phiên bản cố định cho v1.5, đề xuất dùng hosted; nếu chỉ có `drex-latest`, đề xuất tự host v1.5 trên Modal L4. Báo cáo và chờ quyết định.
- **A7:** nếu không provider nào trả logprob và cũng không hỗ trợ JSON schema, báo cáo và chờ.
- Mọi điểm mà code hiện tại mâu thuẫn với tài liệu này.

---

## 10. Hoàn thành khi

- B0–B6 khớp kiểm tra chéo.
- Mọi router P1 có kết quả dev và test, log đầy đủ, kiểm chứng 30/30.
- Tính lại được token và chi phí hệ của mọi cấu hình theo cả ba cách đo chỉ từ log và bảng chi phí, không cần chạy lại.
- Ước lượng độ trễ worker đã được kiểm chứng trên 30 bài (hoặc đã báo cáo lý do không đạt).
- Có báo cáo với bảng kết quả, kiểm định, chi phí thực và danh sách sai khác.
- Mọi thứ đã commit; tag đóng băng có trước lần chạy test đầu tiên.
