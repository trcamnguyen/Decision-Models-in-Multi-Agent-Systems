# Nhiệm vụ cho Claude Code: Router protocol v7 (Laya render, action mask, log xác suất)

Ngày lập: 2026-12-02. Người giao: nhóm KLTN. Đọc hết file này trước khi sửa bất kỳ dòng nào.

## 0. Quy tắc branch (bắt buộc)

- **Mọi thay đổi chỉ diễn ra trên branch `laya_td_mbpp_pilot`.**
- **Không sửa, không commit, không rebase, không push lên branch `mbpp_dynamic_routing`.** Branch này là bản gốc của teammate và phải giữ nguyên để tái lập kết quả v5/v6.
- Code routerlab được **sao chép một chiều** từ `mbpp_dynamic_routing` sang `laya_td_mbpp_pilot`, rồi sửa trên bản sao.
- Không push lên remote, không force, không xóa branch. Chỉ commit cục bộ; hỏi người dùng trước khi push.
- Không sửa `main`.

### 0.1. Thiết lập làm việc an toàn

Working tree hiện đang ở `main`. Thư mục `laya_td_mbpp_pilot/` trong working tree đang bị `.gitignore` của `main` bỏ qua và chứa dữ liệu không có trong git (`runs/`, `.research/` với cache model Laya/Qwen, `data/`). **Không checkout đè lên thư mục này và không xóa gì trong đó.** Dùng một worktree riêng:

```bash
cd <thư mục KLTN>
git status                      # phải sạch; nếu không, dừng và báo người dùng
git worktree add ../KLTN-laya-v7 laya_td_mbpp_pilot
cd ../KLTN-laya-v7
git checkout mbpp_dynamic_routing -- routerlab requirements.txt   # sao chép một chiều
git status                      # chỉ thấy routerlab/ và requirements.txt mới thêm
git commit -m "Import routerlab snapshot from mbpp_dynamic_routing@d438ce7 (read-only source)"
```

Ghi commit nguồn (`git rev-parse mbpp_dynamic_routing`) vào `routerlab/docs/PROTOCOL_V7_VI.md` (mục 6). Sau bước này, branch `mbpp_dynamic_routing` không được động tới nữa.

Cache Laya đã có sẵn trong working tree gốc, dùng lại thay vì tải mới:

```bash
export HF_HOME="<thư mục KLTN>/laya_td_mbpp_pilot/.research/huggingface"
export HF_HUB_CACHE="$HF_HOME/hub"
export HF_HUB_OFFLINE=1
```

Trên Windows PowerShell dùng `$env:HF_HOME=...` tương ứng.

### 0.2. Nguồn tham khảo trong branch

| Nguồn | Vai trò |
|---|---|
| `routerlab/` (vừa sao chép) | Khung chính sẽ sửa |
| `laya_td_mbpp_pilot/src/slm_mas/routers/laya_td.py` | `LayaRenderer`: đo token bằng `laya.common.build_head/build_sequence`, phát hiện cắt option/instruction/state |
| `laya_td_mbpp_pilot/src/slm_mas/context.py` | `ContextBuilder.routing` + `excerpt`: chia ngân sách code 65% / analysis 25% / events 10%, render lại tới khi vừa |
| `laya_td_mbpp_pilot/src/slm_mas/state.py` | `legal_actions`: mask theo trạng thái |
| `laya_td_mbpp_pilot/.research/sdk/laya/common.py` | Mã SDK laya 0.4.37 (giới hạn 48 token/option, `head_max_len`, `parallel_layout`) |

**Không import `slm_mas` từ `routerlab`.** Chuyển logic sang module mới trong `routerlab` (ghi rõ nguồn trong docstring) để hai package độc lập.

## 1. Bối cảnh: vì sao cần sửa

- Ở v5, Laya chọn STOP trước khi có code ở 97% task (Final Plus 2,38%). Ở pilot A, Laya không bao giờ STOP và phân phối xác suất gần như không đổi dù test pass hay fail. Hai kiểu lỗi ngược nhau của cùng một checkpoint cho thấy input đang chi phối kết quả.
- `LayaAdapter.decide` (`routerlab/src/routerlab/decision_models.py`) gọi `agent.predict(..., max_len=1024)` mà không truyền `head_max_len`. Log v5 (`log/full-laya-typed-v5-pinned-s42`) cho thấy **state không bị cắt** (`input_truncated` = false và `state_tokens_dropped` = 0 ở cả 650 quyết định; state khoảng 190–480 token). Vấn đề thật là phân phối gần đều: entropy chuẩn hóa trung vị 0,994, xác suất lớn nhất trung vị 0,24 trên 5 action, khoảng cách top1–top2 trung vị 0,026. STOP thắng edge_case_analyst ở bước đầu chỉ nhờ chênh lệch khoảng 0,01. SDK không báo việc cắt phần câu hỏi/option, nên vẫn phải đo (5 capability card dài 31–40 từ có thể vượt giới hạn 48 token/option và `head_max_len`). Payload v6 còn lặp code hai lần và chứa `agent_profiles`, nên ở v6 state dài hơn nhiều so với v5.
- `DecisionModelRouter.select` (`routers.py`) biến output không hợp lệ thành STOP, nên lỗi adapter bị tính thành quyết định dừng.
- B luôn hiện đủ 5 action. Ở v5, JEV và Luna sinh 84–85 quyết định chọn executor khi đã hết bước.

Mục tiêu của nhiệm vụ 1 vì vậy là: (a) đo chính xác phần câu hỏi/option có bị cắt không, (b) loại input làm nhiễu, rồi (c) kiểm tra xem Laya có còn phân phối gần đều không. Nếu vẫn đều sau khi input sạch thì kết luận checkpoint không chuyển giao sang bài toán này, và đó cũng là một kết quả cần báo cáo.

## 2. Nguyên tắc thiết kế v7

1. **Không phá v5/v6.** Mọi hành vi mới nằm sau `protocol.version: v7` hoặc các trường config mới có giá trị mặc định giữ đúng hành vi cũ. Config v5/v6 hiện có phải chạy ra kết quả y như trước. Test cũ phải pass.
2. **Một biểu diễn trạng thái chung cho mọi router trong điều kiện chính.** Mọi router (Laya, JEV, Luna, DREX, LLM, heuristic) nhận cùng `RouterViewV7` (mục 3.2), cùng mô tả action ngắn và cùng tập action hợp lệ. Chỉ phần wire format của adapter được khác.
3. **Fail-closed, không fallback âm thầm.** Bị cắt input, output không hợp lệ hoặc phân phối sai định dạng thì đều ghi lỗi có phân loại. Không đổi thành STOP và không chọn hộ.
4. **Mọi quyết định đều tái dựng được từ log**, không cần gọi lại model.

## 3. Nhiệm vụ 1: Render input cho Laya đúng ngân sách

### 3.1. Đo hiện trạng trước khi sửa

Viết `routerlab/scripts/measure_laya_input.py`. Script nạp tokenizer Laya từ cache, lấy 3 state thật (trước khi có code, có code và Base fail, có code và Base pass) dựng bằng `RoutingStateV6.to_router_payload()`, rồi gọi `laya.common.build_head/build_sequence` với đúng tham số mà `LayaAdapter` hiện truyền. Ghi ra `routerlab/verification/laya_input_v6_baseline.json` các số liệu sau: head_len, số token mỗi option trước và sau cắt, `options_distinct`, `tokens_per_option`, instruction có bị cắt không, `state_tokens`, `state_tokens_dropped`, và các trường JSON còn lại sau khi cắt. Kết quả này là bằng chứng cho báo cáo; không sửa số.

### 3.2. `RouterViewV7`: view gọn, dùng chung

Tạo `routerlab/src/routerlab/router_view.py`:

- Phần **bắt buộc** (không bao giờ bị cắt; nếu không vừa thì raise `RouterInputOverflow`):
  - mô tả task và `entry_point`;
  - `budget`: số bước còn lại / tối đa, số lần chạy Base còn lại;
  - `code_exists`, `code_version`;
  - Base feedback gần nhất: status, passed/total, failure kind, summary (tối đa 96 token Laya, có marker khi bị cắt);
  - lỗi sinh code gần nhất nếu có;
  - code version mà findings mới nhất dựa trên (để biết findings có còn hợp lệ).
- Phần **tùy chọn**, chia ngân sách còn lại theo tỷ lệ 65/25/10 như `slm_mas/context.py`:
  - `code`: lấy prefix:suffix 2:1 theo dòng, thêm marker `CODE_EXCERPT_INCOMPLETE`;
  - `findings`: findings còn hợp lệ của logic_reviewer và edge_case_analyst, lấy prefix theo dòng, marker `FINDINGS_EXCERPT_INCOMPLETE`;
  - `events`: các sự kiện gần nhất, ưu tiên mới nhất, marker `EVENTS_EXCERPT_INCOMPLETE`.
  - Phần ngân sách không dùng hết được chuyển lại cho code, rồi tới findings.
- **Bỏ khỏi view:** `agent_profiles` (mô tả action đã nằm trong câu hỏi), các trường compatibility lặp lại (`current_code`, `task_prompt`, ...), hash và fingerprint.
- Render thành văn bản ổn định (JSON canonical với `sort_keys` cho phần bắt buộc, sau đó là các khối `code:`/`findings:`/`events:`) để mọi router đọc cùng một chuỗi.
- Bộ đếm token được inject vào: Laya dùng tokenizer Laya; router khác dùng tokenizer của chính nó nếu có, nếu không thì dùng tokenizer Laya làm thước đo chung. Ghi rõ `token_count_method`.
- **Ngân sách trong điều kiện chính:** mọi router nhận view đã rút gọn theo ngân sách của Laya (`max_len` 1024). Như vậy biểu diễn trạng thái được giữ cố định giữa các router, đúng như đề cương yêu cầu. Thêm tùy chọn `router_view_budget: model_native` làm ablation cho router context dài.

### 3.3. Mô tả action ngắn, dùng chung

Trong `capabilities.py`, thêm `ROUTER_OPTION_DESCRIPTIONS_SHORT`, mỗi action tối đa 12 từ và tối đa 24 token Laya. Các mô tả phải phân biệt được ngay từ những token đầu (không mở đầu giống nhau). Gợi ý ban đầu (được chỉnh, nhưng phải đo lại):

| Action | Mô tả ngắn |
|---|---|
| coder | Write a new complete solution; Base tests run automatically. |
| logic_reviewer | Find logic errors in current code; no code change. |
| edge_case_analyst | List boundary inputs the code may mishandle; no code change. |
| repair_agent | Fix the current code using test feedback and findings. |
| STOP | Submit the current code and end the episode. |

Câu hỏi (`QUESTION_INSTRUCTIONS`) cũng có bản ngắn, tối đa 40 token, ví dụ: `"Which action should run next to solve the task within the remaining budget?"`. Thêm config `protocol.router_option_style: short | full`. Mặc định của v7 là `short` cho **mọi** router; `full` (capability card v6) giữ lại làm ablation.

### 3.4. `LayaAdapter` mới

Trong `decision_models.py`, thêm `LayaAdapterV7` (giữ nguyên `LayaAdapter` cũ cho v5/v6):

- Nhận config `max_len` (mặc định 1024) và `head_max_len` (mặc định 256), cả hai **truyền tường minh** vào `predict`.
- Chuyển `LayaRenderer.measure` từ `slm_mas/routers/laya_td.py` vào `routerlab/src/routerlab/laya_render.py`. Hàm này so sánh toàn bộ span instruction và từng span option với bản chưa cắt, kiểm tra `options_distinct == số option`, trả `state_tokens_dropped`, `rendered_input_hash` và token ids đã render.
- Vòng render: `RouterViewV7` gọi `measure` và giảm phần tùy chọn tới khi `total_len <= max_len` và `state_tokens_dropped == 0`.
- Trước khi gọi `predict`: render lại và so `rendered_input_hash`. Nếu option hoặc instruction bị cắt, `state_tokens_dropped > 0`, hoặc hash lệch thì raise `RouterInputTruncated`, **không gọi model**.
- Sau `predict`: nếu `usage.truncated` là true thì raise tương tự.
- Nạp model: pin `revision`, `backend="eager"`, không `fast`/`compile`, tắt autocast, ghi `device` và `dtype` thật. Biến warning "GPU memory exceeded during inference" thành lỗi (như A) để không có lần suy luận lại ẩn trên CPU. Giữ workaround Windows `_load_laya` hiện có.
- Không dùng `predict_long`, không dùng tự động chọn checkpoint, không dùng teacher.

### 3.5. Router không còn fallback STOP

Trong `routers.py` (`DecisionModelRouter.select`, `ModelRouter.select`), khi protocol là v7:

- Lựa chọn nằm ngoài tập action hợp lệ, refusal, thiếu `choice`, hoặc exception của adapter → trả `RouterDecision` đánh dấu `valid=False` kèm `error_category` (`router_input_truncated`, `router_input_overflow`, `router_invalid_choice`, `router_refusal`, `router_transport_error`, `router_distribution_invalid`).
- Workflow (`_run_e3`) gặp quyết định không hợp lệ → **kết thúc episode** với `termination_reason="router_error:<category>"` và nộp code hiện tại nếu có. Không thử lại, không chọn hộ.
- Metrics tách riêng: tỷ lệ episode kết thúc vì lỗi router, theo từng category. Lỗi hạ tầng (transport) được đưa ra khỏi mẫu số "valid episodes", giống quy tắc mẫu số của A, nhưng vẫn báo cáo con số.

### 3.6. Kiểm thử cho nhiệm vụ 1

- Unit test dùng tokenizer giả (đếm theo từ) để kiểm tra: phần bắt buộc không bao giờ bị cắt; marker xuất hiện khi rút gọn; tỷ lệ 65/25/10 và việc chuyển phần thừa; overflow → raise.
- Unit test với agent giả: bị cắt → không gọi `predict`; `usage.truncated` → lỗi; hash lệch → lỗi.
- Integration test (bỏ qua nếu không có cache): tokenizer Laya thật, 3 state ở mục 3.1 render với mô tả ngắn → không cắt, `options_distinct == n`. Ghi `routerlab/verification/laya_input_v7.json` để đối chiếu với baseline.

## 4. Nhiệm vụ 2: Action mask là điều kiện chính

### 4.1. Quy tắc tập action hợp lệ (v7, `protocol.action_mask: masked`)

Thêm hàm thuần `legal_actions(session_view) -> tuple[str, ...]` trong `routerlab/src/routerlab/action_mask.py`. Thứ tự hiển thị luôn lọc theo thứ tự chuẩn `coder, logic_reviewer, edge_case_analyst, repair_agent, STOP`.

| Trạng thái | Action hợp lệ |
|---|---|
| Chưa có code | coder, logic_reviewer, edge_case_analyst |
| Có code, còn bước | coder, logic_reviewer, edge_case_analyst, repair_agent, STOP |
| Còn bước nhưng hết lượt chạy Base (`can_run_base(reserve_final=True)` false) | logic_reviewer, edge_case_analyst, STOP (và không có action sinh code) |
| Hết bước, hoặc hết thời gian | (không gọi router) |

- **STOP khi chưa có code bị loại** vì không có gì để nộp. Quy tắc này khớp với A. Ghi trong `PROTOCOL_V7_VI.md` rằng đây là một quyết định thiết kế cần GVHD xác nhận, và giữ config `stop_requires_candidate: true` để có thể đổi.
- **Hết bước hoặc hết thời gian:** controller kết thúc episode với `termination_reason = step_budget_exhausted` hoặc `wall_time_exhausted`, **không gọi router**. Một câu hỏi chỉ có một lựa chọn là không có thông tin. Không ghi bước này là quyết định của router; metric `budget_violation` phải bằng 0 trong v7 masked.
- Nếu tập hợp lệ chỉ còn đúng một phần tử ở các trạng thái khác (không xảy ra với bảng trên, nhưng phòng trường hợp config đổi), controller thực hiện luôn action đó và ghi `forced_action=true`, không gọi router.

### 4.2. Đưa mask vào mọi router

- `RoutingState` và `RoutingStateV6` hiện `raise` nếu `action_space != ROUTER_ACTIONS`. Với v7, tạo `RoutingStateV7` (hoặc thêm cờ theo protocol) cho phép `action_space` là tập con theo thứ tự chuẩn. Giữ nguyên kiểm tra cũ cho v5/v6.
- Decision model: `criteria` của câu hỏi chỉ chứa action hợp lệ, theo đúng thứ tự trong `action_space`.
- `ModelRouter` (LLM): prompt v7 chỉ liệt kê action hợp lệ; output ngoài tập là lỗi (mục 3.5).
- `HeuristicRouter`: kiểm tra lựa chọn của nó luôn nằm trong tập hợp lệ (assert trong test).
- Xác suất nhận về được kiểm tra: đúng các key hợp lệ, không NaN, không âm, tổng bằng 1 trong dung sai 0,0003 (SDK làm tròn 4 chữ số; giá trị của A). **Không renormalize, không softmax lại.** Sai thì lỗi `router_distribution_invalid`. Với provider không trả xác suất thì ghi `null`, không ghi 0.

### 4.3. Ablation không mask

`protocol.action_mask: unmasked` giữ đúng hành vi v6: hiện đủ 5 action, `repair_agent` trước code là `action_rejected` có tốn bước, chọn executor khi hết bước là `budget_violation`. Đây là điều kiện ablation, không phải điều kiện chính.

### 4.4. Kiểm thử cho nhiệm vụ 2

- Bảng ở 4.1 được kiểm tra bằng các test tham số hóa.
- Test workflow: hết bước thì router không được gọi (đếm số lần gọi bằng router giả); `budget_violation == 0`; router trả action ngoài tập thì episode kết thúc với `router_error:router_invalid_choice`.
- Test hồi quy: config v6 cũ chạy với router giả cho ra đúng chuỗi action và metrics như trước khi sửa (snapshot).

## 5. Nhiệm vụ 3: Log xác suất, calibration, độ nhạy

### 5.1. Log ở mọi quyết định (e2e)

Mỗi router step trong `public_trace.jsonl` và `episodes/<task>/` ghi thêm:

- `legal_actions` (theo thứ tự đã hiển thị), `option_order`, `option_style`, `router_view_hash`, `rendered_input_hash`;
- `probabilities` thô (dict action → giá trị như provider trả), `prob_sum`, `argmax`, `chosen`, `confidence_top1`, `margin_top1_top2`, `entropy` (nats), `normalized_entropy` (chia cho log(số option));
- các trường render của Laya: `head_len`, `state_len`, token bị bỏ theo từng trường (code/findings/events), cờ cắt;
- `router_latency_ms`, `router_usage`.

Không log đường dẫn hay khóa API. Thêm vào `metrics.json` (chỉ khi v7): phân bố action theo vị trí bước, entropy trung bình theo bước, tỷ lệ quyết định có `confidence_top1 < 0.5`, và số episode mà chuỗi action giống hệt nhau (dấu hiệu policy không phụ thuộc state như ở pilot A).

### 5.2. Bộ probe quyết định có nhãn

Tạo `routerlab/probes/`:

- `schema.md`: mỗi probe là một dòng JSONL gồm `probe_id`, `category`, `router_view` (đúng định dạng `RouterViewV7` đã render sẵn trường), `legal_actions`, `acceptable_actions` (tập con, có thể nhiều hơn một), `preferred_action` (tùy chọn), `rationale`, `source` (`synthetic` hoặc `trace:<run_id>/<task_id>/<step>`), `labelers`.
- `probes_v1.jsonl`: khoảng 60–100 probe chia theo các nhóm tối thiểu sau:
  1. chưa có code → coder (hoặc reviewer/analyst nếu đề bài mơ hồ);
  2. code có lỗi cú pháp hoặc import → repair_agent hoặc coder;
  3. Base fail, chưa có findings còn hợp lệ → logic_reviewer, edge_case_analyst, repair_agent;
  4. Base fail, đã có findings còn hợp lệ → repair_agent;
  5. Base pass, code ổn định qua nhiều phiên bản → STOP;
  6. Base pass, còn nhiều bước, chưa review → STOP hoặc edge_case_analyst;
  7. còn đúng 1 bước, Base fail → repair_agent;
  8. code không đổi sau 2 lần sửa liên tiếp → logic_reviewer hoặc coder (đổi hướng).
- Probe lấy từ trace thật chỉ được dùng task thuộc **dev split** (mục 6.2), và ghi vào ledger exposure.
- **Nhãn do người gán, không do Claude Code tự quyết.** Claude Code chỉ tạo file `probes_v1.unlabeled.jsonl` với `acceptable_actions` để trống, và một script `routerlab probe-label-stats` tính độ đồng thuận (Cohen's kappa) khi có nhãn của hai người. Probe có hai nhãn không giao nhau thì bị loại khỏi bộ chính.

### 5.3. Lệnh `routerlab probe`

```bash
routerlab probe --config configs/<router>_v7.yaml --probes probes/probes_v1.jsonl --out runs/probes/<run_id>
```

Lệnh này chạy router trên từng probe (không gọi worker, không chạy test) và ghi:

- **Độ chính xác:** `chosen ∈ acceptable_actions`, tổng thể và theo `category`; so với baseline random (đều trên tập hợp lệ) và baseline "luôn chọn action phổ biến nhất".
- **Calibration** (cho router có xác suất): ECE với 10 bin bằng nhau theo confidence top-1, Brier score đa lớp (đích là phân phối đều trên `acceptable_actions`), dữ liệu reliability diagram.
- **Selective prediction** (phục vụ ý "chuyển quyết định không chắc chắn sang mô hình mạnh hơn"): đường coverage–accuracy khi chỉ giữ quyết định có confidence ≥ ngưỡng, và AURC. Ghi rõ đây là phân tích ngoại tuyến; điều kiện e2e chính không dùng ngưỡng.

### 5.4. Kiểm tra độ nhạy với thứ tự và tên option

Trong cùng lệnh probe, thêm `--sensitivity`:

- **Thứ tự:** với mỗi probe, chạy mọi hoán vị nếu có tối đa 4 action hợp lệ (24 hoán vị); nếu có 5 thì dùng 5 phép dịch vòng và đảo ngược (10 thứ tự). Ánh xạ lại xác suất về tên action trước khi so sánh.
- **Tên option:** ba biến thể: tên gốc; tên trung tính (`option_a`, ...) giữ nguyên mô tả; tên đồng nghĩa (`writer`, `logic_checker`, `boundary_checker`, `fixer`, `submit`). Map ngược về action gốc.
- **Mô tả:** mô tả ngắn và một bản paraphrase do người viết (`ROUTER_OPTION_DESCRIPTIONS_SHORT_ALT`), cùng giới hạn token.
- **Metric:** tỷ lệ đổi quyết định so với điều kiện gốc; Jensen–Shannon divergence trung bình giữa các phân phối; độ lệch vị trí (tần suất chọn theo vị trí hiển thị so với kỳ vọng đều); độ chính xác trên probe theo từng biến thể.
- SDK laya có `parallel_layout` được mô tả là bất biến với thứ tự. Kiểm tra trong `laya/agent.py` xem `predict` mặc định có dùng layout này không, ghi kết luận vào `PROTOCOL_V7_VI.md`, và **vẫn đo thực nghiệm**.

### 5.5. Kiểm thử cho nhiệm vụ 3

- Router giả có xác suất cố định → ECE, Brier, AURC khớp giá trị tính tay.
- Ánh xạ hoán vị và đổi tên khi map ngược phải đúng (test round-trip).
- Không có test nào gọi mạng hoặc tải model.

## 6. Config, tài liệu và chạy lại

### 6.1. Config mới (không sửa config cũ)

Tạo trong `routerlab/configs/`:

- `mbpp_e3_laya_hf_qwen25_coder_7b_v7.yaml`: Laya, masked, short, view dùng chung;
- `mbpp_e3_laya_hf_qwen25_coder_7b_v7_unmasked.yaml`: ablation không mask;
- `mbpp_e3_laya_hf_qwen25_coder_7b_v7_fullcards.yaml`: ablation capability card dài;
- cấu hình v7 masked/short tương ứng cho JEV, Luna, GPT-6 Sol, heuristic, E1 và E2 (E1/E2 không có router nhưng phải cùng worker, ngân sách và evaluator).

Mọi config v7 dùng cùng expert Qwen2.5-Coder-7B (HF endpoint như các config `*_hf_qwen25_coder_7b_v6.yaml`), temperature 0, 7 bước, 20 lần chạy Base, 900 giây. Credential lấy từ biến môi trường; không ghi khóa vào file.

### 6.2. Split dev/test

Tạo `routerlab/manifests/mbpp_plus_v7_dev60_s42.json` (60 task, seed 42) và phần bù `mbpp_plus_v7_test318_s42.json` từ `mbpp_plus_full.json`. Dev dùng để chỉnh render, mô tả và probe. Test **không được chạy** cho tới khi người dùng xác nhận protocol đã đóng băng.

### 6.3. Tài liệu

Viết `routerlab/docs/PROTOCOL_V7_VI.md` (tiếng Việt), gồm: commit nguồn của routerlab; khác biệt v6 → v7 theo từng mục 3–5; bảng đo baseline (mục 3.1) so với v7 (mục 3.6); quy tắc mask và các quyết định cần GVHD xác nhận; các lệnh chạy; quy tắc mẫu số và phân loại lỗi.

### 6.4. Chạy lại (theo thứ tự, dừng nếu bước trước lỗi)

1. `python -m unittest discover -s routerlab/tests -v`: mọi test cũ và mới pass.
2. `scripts/measure_laya_input.py` → baseline v6 và v7.
3. Smoke: `routerlab run --config configs/mbpp_e3_laya_hf_qwen25_coder_7b_v7.yaml --limit 1 --fast-check --fail-fast`.
4. Chạy Laya v7 masked, unmasked và fullcards trên **dev60** (không `--fast-check`).
5. `routerlab probe` (chưa có nhãn thì chỉ chạy `--sensitivity`, phần độ chính xác để trống).
6. Viết `routerlab/docs/LAYA_V7_DEV_REPORT_VI.md`: so sánh với v5 (2,38%, 97% STOP trước code) và pilot A (không STOP lần nào); phân bố action; entropy theo bước; số episode có chuỗi action giống hệt nhau; lỗi theo category. Chỉ mô tả, không kết luận xếp hạng.

**Không chạy** JEV, Luna, GPT-6 Sol hoặc tập test318 nếu người dùng chưa đồng ý (tốn tiền API và làm lộ tập test).

## 7. Tiêu chí hoàn thành

- [ ] Branch `mbpp_dynamic_routing` không đổi: ghi `git rev-parse mbpp_dynamic_routing origin/mbpp_dynamic_routing` trước khi bắt đầu, và khi kết thúc cả hai hash phải y hệt.
- [ ] Mọi commit nằm trên `laya_td_mbpp_pilot`, trong worktree `../KLTN-laya-v7`; thư mục `laya_td_mbpp_pilot/` gốc (có `runs/`, `.research/`) không bị đụng tới.
- [ ] Config v5/v6 cho ra kết quả giống trước (test hồi quy).
- [ ] Trên 3 state đo, input v7 cho Laya có `state_tokens_dropped == 0`, option và instruction không bị cắt, `options_distinct == số option`.
- [ ] Trong v7 masked: `budget_violation == 0`; router không được gọi khi hết bước; không còn fallback STOP.
- [ ] Mỗi quyết định có xác suất thô, entropy, margin, thứ tự option và hash input trong log.
- [ ] `routerlab probe` tính được accuracy, ECE, Brier, AURC và các metric độ nhạy trên router giả.
- [ ] `PROTOCOL_V7_VI.md` và `LAYA_V7_DEV_REPORT_VI.md` đã có.
- [ ] Báo lại cho người dùng: danh sách commit, các quyết định thiết kế đã đưa ra, mọi chỗ còn chặn.

## 8. Khi gặp mơ hồ

Ưu tiên theo thứ tự: (1) quy tắc branch ở mục 0; (2) không phá v5/v6; (3) fail-closed; (4) giữ cố định mọi thứ trừ router. Nếu một quyết định ảnh hưởng tới cách so sánh các router (ví dụ quy tắc mask, ngân sách view, cách tính mẫu số), ghi lại nó vào `PROTOCOL_V7_VI.md` dưới mục "Cần xác nhận" thay vì tự chốt ngầm.
