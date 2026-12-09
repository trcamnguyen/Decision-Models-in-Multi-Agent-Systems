# Router protocol v7: view dùng chung, render Laya đúng ngân sách, action mask

Ngày: 2026-12-02. Phạm vi bản này: mục 0, nhiệm vụ 1 (render input cho Laya) và nhiệm vụ 2 (action mask) trong `CLAUDE_CODE_TASK_router_v7.md`. Nhiệm vụ 3 (log xác suất đầy đủ, calibration, probe, độ nhạy), manifest dev/test và các lần chạy model thật **chưa làm** (xem mục 9).

## 0. Giao thức đã chốt (2026-12-09, không đổi nữa)

* **Phản hồi trong episode:** test Base ẩn, chế độ `feedback_policy: sanitized_diagnostic_v2` (trạng thái, số test pass/tổng, loại lỗi, mã nhận dạng lỗi; không có input, expected, traceback). Agent và router nhận cùng phản hồi này.
* **Chỉ số chính:** tỉ lệ code cuối pass toàn bộ test Plus của MBPP+ v0.2.0, tính trên **377 task** (dev100 + test277). Mbpp/793 bị loại khỏi chỉ số chính vì có 0 test Plus (pass với mọi code); task này vẫn chạy và vẫn có trong log. Trong `metrics.json` của run v7: khóa `primary_metric` (`PRIMARY_METRIC_EXCLUDED_TASKS` trong `metrics.py`).
* Không chuyển sang phương án "chỉ assert công khai" và không thêm TestGen.
* Cách tính `final_success` (chỉ Plus) giữ nguyên.

## 1. Nguồn mã và branch

| Mục | Giá trị |
|---|---|
| Nguồn `routerlab/` | sao chép một chiều từ `mbpp_dynamic_routing@4fae54e2d8e51ce22f5d15589fcede7de78421c3` |
| Ghi chú | File nhiệm vụ ghi `d438ce7`; đầu mút thật của `mbpp_dynamic_routing` là `4fae54e` (commit "update gitignore" ngay sau `d438ce7`, không đổi mã `routerlab`). Đã dùng `4fae54e`. |
| `mbpp_dynamic_routing` / `origin/mbpp_dynamic_routing` | đều `4fae54e` trước và sau khi làm; không sửa, không commit lên branch này |
| Nơi làm việc | worktree `../KLTN-laya-v7`, branch phụ `laya_v7_work` tạo từ `laya_td_mbpp_pilot@a5d4ca5` (không tạo được worktree trực tiếp trên `laya_td_mbpp_pilot` vì branch này đang được checkout ở thư mục `KLTN` gốc). Khi người dùng đồng ý, fast-forward `laya_td_mbpp_pilot` tới `laya_v7_work`. |
| Thư mục gốc `laya_td_mbpp_pilot/` (có `runs/`, `.research/`, `data/`) | chỉ đọc; không sửa, không xóa |

`routerlab` không import `slm_mas`. Logic lấy từ pilot được chép sang module mới, có ghi nguồn trong docstring:

| Module mới | Nguồn |
|---|---|
| `src/routerlab/laya_render.py` | `slm_mas/routers/laya_td.py::LayaRenderer.measure` |
| `src/routerlab/router_view.py` | `slm_mas/context.py::excerpt`, `ContextBuilder.routing` |
| `src/routerlab/action_mask.py` | `slm_mas/state.py::legal_actions` (ý tưởng; bảng luật theo mục 4.1) |

## 2. Không phá v5/v6

* Mọi hành vi mới chỉ bật khi `protocol.version: v7`. Các trường mới của `ProtocolConfig` mặc định là `None`, nên `config.json` của run v5/v6 cũ vẫn resume được (resume bỏ qua trường `null`). Config v5/v6 khai báo trường v7 sẽ bị từ chối.
* `tests/test_regression_v5_v6.py` chụp snapshot chuỗi action, lý do kết thúc và metrics của 10 kịch bản v5/v6 (gồm cả "lựa chọn không hợp lệ thành STOP" và "chọn executor khi hết bước") **trên mã vừa import, trước khi sửa**. Snapshot vẫn khớp sau mọi thay đổi.
* `LayaAdapter`, câu hỏi dài và capability card v6 giữ nguyên.

## 3. Đo hiện trạng v6 và so sánh với v7

Script: `scripts/measure_laya_input.py`. Chỉ nạp tokenizer Laya đã pin (`convaiinnovations/laya-typed-decisions@989e28fe…`, laya 0.4.37), không nạp trọng số, không suy luận. Gọi đúng `laya.common.build_head` / `build_sequence`. Kết quả gốc: `verification/laya_input_v6_baseline.json` và `verification/laya_input_v7.json` (không sửa số).

State đo (`verification/laya_input_states.json`): đề bài, code và kết quả Base công khai lấy từ run thật `laya_td_mbpp_pilot/runs/20261122T081546-real-b765bb5a` (Mbpp/18, Mbpp/749); findings là hai câu trích từ artifact `analysis-003` của run đó. State được dựng qua chính `_Session` của workflow. State thứ tư là code tổng hợp dài 4.000 ký tự để thử giới hạn.

**Hiệu chỉnh so với ước tính trong file nhiệm vụ.** `LayaAdapter` v6 không truyền `head_max_len`, nhưng `Agent.predict` không dùng mặc định 192 mà lấy `head_max_len` trong `rl_agent_config.json` của checkpoint, là **256**. Số đo dưới đây dùng 256.

### 3.1. v6 (câu hỏi dài + 5 capability card, `max_len=1024`, `head_max_len=256`)

| State | head | Câu hỏi (token gốc → còn lại) | Option (gốc → còn lại) | state_tokens | state_tokens_dropped |
|---|---|---|---|---|---|
| chưa có code | 259 | 93 → 19 | coder 53→48, logic_reviewer 62→48, edge_case_analyst 65→48, repair_agent 53→48, STOP 40→40 | 684 | 0 |
| code + Base fail | 259 | 93 → 19 | như trên | 2.774 | **2.010** |
| code + Base pass | 259 | 93 → 19 | như trên | 2.012 | **1.248** |
| code dài (tổng hợp) | 259 | 93 → 19 | như trên | 4.571 | **3.807** |

* Số "còn lại" của câu hỏi tính cả tiền tố `choice question:` mà SDK thêm vào. Câu hỏi bị cắt ở mọi state.
* SDK cắt mỗi option ở 48 token. Bốn card executor dài 53–65 token nên bị cắt; chỉ STOP còn nguyên. `options_distinct` vẫn bằng 5 (các card không bị trùng sau khi cắt), nhưng phần cuối mỗi card (Availability/Cost) bị mất.
* Khi đã có code, SDK cắt phần đuôi state. Payload v6 xếp `current_state` (có `artifacts` lặp lại code, findings, events) trước, nên toàn bộ các trường sau đó bị bỏ: `agent_profiles`, `budget`, `constraints`, `task_prompt`, `current_code`, `code_version`, `base_feedback`, `logic_review`, `edge_cases`, `action_history`, `action_space`; `current_state` bị cắt giữa chừng. **Laya v6 không thấy ngân sách còn lại** trong mọi state đã có code.

### 3.2. v7 (câu hỏi ngắn + mô tả ngắn + mask, `max_len=1024`, `head_max_len=256`)

| State | Action hợp lệ | head | state | total | Câu hỏi | Option (token) | state_tokens_dropped | Ghi chú |
|---|---|---|---|---|---|---|---|---|
| chưa có code | 3 | 77 | 157 | 235 | 17 → 17 | 14 / 19 / 21 | 0 | |
| code + Base fail | 5 | 106 | 451 | 558 | 17 → 17 | 14 / 19 / 21 / 14 / 13 | 0 | |
| code + Base pass | 5 | 106 | 300 | 407 | 17 → 17 | như trên | 0 | |
| code dài (tổng hợp) | 5 | 106 | 915 | 1.022 | 17 → 17 | như trên | 0 | code rút gọn, bỏ 627 token, có `CODE_EXCERPT_INCOMPLETE` |

Ở cả 4 state: câu hỏi và mọi option còn nguyên, `options_distinct == số option`, `state_tokens_dropped == 0`. Test tích hợp `tests/test_laya_adapter_v7.py::LayaTokenizerIntegrationTests` kiểm tra lại điều này mỗi lần chạy (tự bỏ qua nếu không có cache tokenizer).

## 4. Khác biệt v6 → v7

### 4.1. `RouterViewV7` (`router_view.py`)

* **Phần bắt buộc** (không bao giờ bị cắt; không vừa thì `RouterInputOverflow`): đề bài và `entry_point`; `budget` (bước còn/tối đa, lượt Base còn/tối đa); `code_exists`, `code_version`; Base feedback gần nhất (status, passed/total, `failure_kind`, summary tối đa 96 token có `SUMMARY_EXCERPT_INCOMPLETE`); lỗi sinh code gần nhất (chỉ khi xảy ra sau candidate hiện tại); `findings_based_on_code_version`.
* **Phần tùy chọn**, chia phần còn lại 65/25/10: `code` (prefix:suffix khoảng 2:1 theo dòng, `CODE_EXCERPT_INCOMPLETE`), `findings` (chỉ findings còn hợp lệ của logic_reviewer và edge_case_analyst, `FINDINGS_EXCERPT_INCOMPLETE`), `events` (giữ sự kiện mới nhất, `EVENTS_EXCERPT_INCOMPLETE`). Phần không dùng hết được trả lại cho code, rồi findings, rồi events.
* **Bỏ khỏi view:** `agent_profiles`, các trường compatibility lặp lại, hash và fingerprint, `role_progress`, `action_history`.
* Render: JSON canonical (`sort_keys`) cho phần bắt buộc, sau đó các khối `code:` / `findings:` / `events:`. Mọi router đọc cùng một chuỗi. Log có `router_view_hash`, `rendered_input_hash`, `token_count_method`, số token trước/sau và bị bỏ theo từng trường.
* **Ngân sách trong điều kiện chính** (`router_view_budget: laya_shared`): mọi router nhận view đã rút gọn theo ngân sách Laya (`max_len` 1024, đo bằng tokenizer Laya). Router không phải Laya chỉ nạp tokenizer Laya làm thước đo chung. `model_native` là ablation (cùng thước đo, ngân sách = `context_limit` của router).

### 4.2. Mô tả action ngắn (`capabilities.py`)

| Action | Mô tả ngắn (v7) | Số từ |
|---|---|---|
| coder | Write a new complete solution; Base tests run automatically. | 9 |
| logic_reviewer | Find logic errors in the current code or plan; no code change. | 12 |
| edge_case_analyst | List boundary inputs the solution may mishandle; no code change. | 10 |
| repair_agent | Fix the current code using test feedback and findings. | 9 |
| STOP | Submit the current code and end the episode. | 8 |

Câu hỏi: `Which action should run next to solve the task within the remaining budget?` (17 token Laya kể cả tiền tố). Mỗi mô tả ≤ 12 từ và ≤ 24 token Laya (đo được 13–21), mở đầu bằng 5 động từ khác nhau. So với gợi ý trong file nhiệm vụ, đã sửa hai mô tả vì logic_reviewer và edge_case_analyst hợp lệ cả khi chưa có code: "current code" → "current code or plan", "the code" → "the solution".

`protocol.router_option_style: short | full`; mặc định v7 là `short` cho mọi router. `full` dùng lại câu hỏi dài và capability card v6 (ablation).

### 4.3. `LayaAdapterV7` (`decision_models.py`)

* Truyền tường minh `max_len` (1024) và `head_max_len` (256) vào `predict`; state là chuỗi view, câu hỏi chỉ chứa option hợp lệ.
* Trước `predict`: đo lại bằng `LayaRenderer`; nếu câu hỏi hoặc option bị cắt, `state_tokens_dropped > 0`, hoặc `rendered_input_hash` lệch với hash lúc dựng view thì `RouterInputTruncated`, **không gọi model**. Sau `predict`: `usage.truncated` → `RouterInputTruncated`; `cpu_fallback_count` tăng → `router_transport_error`.
* Nạp model: bắt buộc pin `revision` (kiểm tra revision nạp được), `backend="eager"`, `fast=False`, `compile=False`, `amp_enabled=False`; cảnh báo "GPU memory exceeded during inference" bị biến thành lỗi để không có lần suy luận lại ẩn trên CPU; ghi `laya_device`, `laya_dtype` thật. Giữ workaround Windows `_load_laya`. Không dùng `predict_long`, không tự chọn checkpoint, không teacher.
* Kiểm tra `laya.__version__ == 0.4.37` lúc nạp; sai thì `LayaSDKVersionMismatch`.

### 4.4. Không còn fallback STOP (`routers.py`, `workflows.py`)

Khi `protocol.version: v7`, `DecisionModelRouter` và `ModelRouter` trả `RouterDecision.error(category)` (`valid=False`, `action_id=NO_ACTION`) thay vì STOP. Workflow kết thúc episode với `termination_reason = "router_error:<category>"` và nộp code hiện tại nếu có. Không thử lại, không chọn hộ. Workflow cũng tự kiểm tra: router trả action ngoài tập hợp lệ → `router_invalid_choice`.

Phân phối xác suất được kiểm tra: đúng các key hợp lệ, không NaN, không âm, tổng bằng 1 trong dung sai 0,0003. Không renormalize, không softmax lại. Provider không trả xác suất thì ghi `null`.

## 5. Action mask (`action_mask.py`, `protocol.action_mask: masked`)

| Trạng thái | Action hợp lệ |
|---|---|
| Chưa có code | coder, logic_reviewer, edge_case_analyst |
| Có code, còn bước, còn lượt Base | cả 5 |
| Có code, còn bước, hết lượt Base (`can_run_base(reserve_final=True)` sai) | logic_reviewer, edge_case_analyst, STOP |
| Chưa có code, hết lượt Base | logic_reviewer, edge_case_analyst |
| Hết bước hoặc hết thời gian | không gọi router; controller kết thúc với `step_budget_exhausted` / `wall_time_exhausted` (thêm `_no_submission` nếu chưa có code) |

* Thứ tự hiển thị luôn theo thứ tự chuẩn `coder, logic_reviewer, edge_case_analyst, repair_agent, STOP`.
* Tập hợp lệ chỉ còn một phần tử → controller thực hiện luôn, ghi `forced_action=true`, không gọi router, không tính lượt gọi model.
* `RoutingStateV7` cho phép `action_space` là tập con theo thứ tự chuẩn; v5/v6 vẫn bắt buộc đủ 5 action.
* `HeuristicRouter`: nếu lựa chọn của nó không hợp lệ (chỉ xảy ra dưới mask) thì chọn STOP nếu hợp lệ, không thì action hợp lệ đầu tiên. Test kiểm tra mọi lựa chọn nằm trong tập hợp lệ.
* `budget_violation` bằng 0 trong v7 masked (kiểm tra bằng test).
* **Ablation** `action_mask: unmasked`: hiện đủ 5 action như v6; `repair_agent` trước code là `action_rejected` tốn bước; chọn executor khi hết bước là `budget_violation` và kết thúc `suppressed_by_budget`.

## 6. Phân loại lỗi và quy tắc mẫu số

| Category | Khi nào |
|---|---|
| `router_input_overflow` | phần bắt buộc của view không vừa `max_len` (router không được gọi) |
| `router_input_truncated` | SDK sẽ cắt câu hỏi/option/state, hash render lệch, hoặc `usage.truncated` |
| `router_invalid_choice` | thiếu `choice`, hoặc lựa chọn ngoài tập hợp lệ |
| `router_refusal` | provider trả refusal |
| `router_distribution_invalid` | phân phối sai key, NaN, âm, hoặc tổng lệch quá 0,0003 |
| `router_transport_error` | lỗi HTTP/mạng/timeout, CPU fallback ẩn, hoặc exception khác của adapter (ghi `exception_type`) |

`metrics.json` (chỉ khi có episode v7) có thêm `router_errors`: số và tỷ lệ episode kết thúc vì lỗi router, đếm theo từng category, `infrastructure_error_episodes`, `valid_episodes`, `final_plus_pass_rate_valid_episodes`; và `forced_actions`. Lỗi hạ tầng (`router_transport_error`) bị loại khỏi mẫu số "valid episodes" như quy tắc của pilot A, nhưng vẫn được báo cáo.

Mỗi bước router trong `public_trace.jsonl` / `episodes/<task>/decisions.jsonl` ghi thêm: `legal_actions`, `option_order`, `option_style`, `action_mask`, `forced_action`, `router_view_hash`, `rendered_input_hash`, `token_count_method`, `head_len`, `state_len`, `total_len`, `options_distinct`, cờ cắt, token bị bỏ theo từng trường, `probabilities` thô (hoặc `null`), `error_category`. `state_snapshots.jsonl` lưu view đã render cho từng bước.

## 7. Config và lệnh chạy

Config mới (config cũ không đổi), cùng expert Qwen2.5-Coder-7B qua HF router, temperature 0, 7 bước, 20 lượt Base, 900 giây, khóa lấy từ biến môi trường:

| File | Điều kiện |
|---|---|
| `configs/mbpp_e3_laya_hf_qwen25_coder_7b_v7.yaml` | Laya, masked, short, view dùng chung (điều kiện chính) |
| `configs/mbpp_e3_laya_hf_qwen25_coder_7b_v7_unmasked.yaml` | ablation không mask |
| `configs/mbpp_e3_laya_hf_qwen25_coder_7b_v7_fullcards.yaml` | ablation capability card dài (xem mục 8) |
| `configs/mbpp_e3_{jev,luna,gpt6_sol,heuristic}_hf_qwen25_coder_7b_v7.yaml` | các router khác, masked/short |
| `configs/mbpp_e{1,2}_hf_qwen25_coder_7b_v7.yaml` | E1/E2: không router, cùng worker, ngân sách, evaluator |

**Worker qua Modal (từ 2026-12-02).** Khi chạy thử, HF router trả lỗi 400 `model_not_supported`: provider `featherless-ai` không còn phục vụ `Qwen/Qwen2.5-Coder-7B-Instruct`, và API `inferenceProviderMapping` của HF cho thấy không còn provider nào cho các model Qwen2.5-Coder. Vì vậy có thêm các config `*_modal_qwen25_coder_7b_v7*.yaml` (Laya main/unmasked/fullcards, heuristic, E1, E2) dùng cùng model, tự host bằng `laya_td_mbpp_pilot/modal_qwen.py` (vLLM, bf16, GPU L4, revision `c03e6d35…`, `max-model-len` 8192, nên `context_limit: 8192`). Endpoint và khóa lấy từ biến môi trường `WORKER_BASE_URL` / `WORKER_API_KEY`; `scripts/run_v7_modal.ps1` đọc chúng từ file kết nối đã mã hóa của pilot, chờ GPU khởi động rồi chạy. **Cần xác nhận:** đổi nhà phục vụ (featherless sang vLLM tự host) có thể làm output của worker khác với các run v6 dù temperature = 0, nên so sánh v7 với v6 phải ghi rõ điểm này.

v7 dùng `workflow.router: decision_model` cho Laya (router kiểu cũ `laya` bị từ chối) và bắt buộc `router_model.revision`. Executor dùng nguyên hợp đồng v6 (prompt `*_v6`, payload artifact v6).

```bash
# Cache Laya có sẵn trong thư mục KLTN gốc (dùng lại, không tải mới)
export HF_HOME="<KLTN>/laya_td_mbpp_pilot/.research/huggingface"
export HF_HUB_CACHE="$HF_HOME/hub"
export HF_HUB_OFFLINE=1

python -m unittest discover -s routerlab/tests -v
python routerlab/scripts/measure_laya_input.py          # ghi verification/laya_input_*.json
routerlab check-models --config configs/mbpp_e3_laya_hf_qwen25_coder_7b_v7.yaml
routerlab run --config configs/mbpp_e3_laya_hf_qwen25_coder_7b_v7.yaml --limit 1 --fast-check --fail-fast
```

Kết quả kiểm thử hiện tại (máy dev, Windows, Python 3.11, laya 0.4.37): 101 test, 100 pass, 1 lỗi môi trường có sẵn từ trước (`test_windows_evalplus.test_evalplus_evaluator_uses_windows_backend_end_to_end`: bản `evalplus` trong môi trường không có `evalplus.evaluate`; lỗi này xuất hiện cả trên mã chưa sửa).

### 7.1. Split dev/test (thay cho dev60/test318 trong file nhiệm vụ)

v5 và v6 chạy toàn bộ 378 task MBPP+ theo thứ tự `sorted(task_ids)` xáo trộn bằng `random.Random(42)` (`manifests/mbpp_plus_full.json` đúng là thứ tự này; `--limit N` không kèm manifest cũng lấy N task đầu của thứ tự này). Theo yêu cầu người dùng, tập pilot v7 là 100 task đầu của cùng thứ tự:

| Manifest | Số task | Vai trò |
|---|---|---|
| `mbpp_plus_v7_dev100_s42.json` | 100 | dev/pilot: chỉnh render, mô tả, probe; chứa nguyên `pilot30` (40 task thuộc cohort A, 60 task thuộc cohort B của v6) |
| `mbpp_plus_v7_dev20_s42.json` | 20 | 20 task đầu của dev100, để chạy nhanh |
| `mbpp_plus_v7_test278_s42.json` | 278 | test giữ lại, `"locked": true` |

Hai tập rời nhau và hợp lại đúng 378 task (`tests/test_v7_split.py`). **Chốt chặn:** với config v7, `routerlab run` từ chối mọi lựa chọn task chạm vào manifest có `"locked": true` (kể cả `--limit` lớn hơn 100), trước khi gọi model hay tạo thư mục run; chỉ mở bằng `--allow-locked-test` sau khi người dùng xác nhận protocol đã đóng băng. Lưu ý: cả 378 task đều đã được chạy ở v5/v6, nên "chưa thấy" chỉ đúng với các lần chỉnh sửa v7, không đúng với lịch sử dự án.

Các lần chạy v7 cho tới nay chỉ dùng task trong dev100: smoke HF và smoke Modal (đều Mbpp/468).

## 8. Cần xác nhận (GVHD / nhóm)

1. **STOP khi chưa có code bị loại khỏi tập hợp lệ** (`stop_requires_candidate: true`, khớp pilot A). Đổi được bằng config.
2. **Ngân sách view chung = ngân sách Laya (1024 token Laya)** cho mọi router trong điều kiện chính. Router context dài bị giới hạn theo Laya; `model_native` là ablation.
3. **Phiên bản SDK Laya.** `routerlab/pyproject.toml` vẫn pin `laya==0.4.31` để giữ v5/v6; đường v7 yêu cầu `laya==0.4.37` (có `head_max_len` và `return_truncation_stats`) và kiểm tra lúc chạy. Một môi trường chỉ cài được một bản, nên cần chốt: cài 0.4.37 cho cả v5/v6 (có thể làm lệch tái lập v5/v6) hay dùng hai môi trường.
4. **Ablation `fullcards` với Laya sẽ dừng ngay quyết định đầu tiên** với `router_error:router_input_truncated`: SDK giới hạn mỗi option 48 token, trong khi 4 card dài 53–65 token (mục 3.1). Theo nguyên tắc fail-closed, v7 không cho chạy input bị cắt. Cần chọn: giữ như vậy (ablation chỉ chứng minh card dài không vừa), hoặc thêm một cờ cho phép cắt chỉ trong ablation này.
5. **Mẫu số:** `router_transport_error` (gồm cả exception không rõ loại của adapter) bị loại khỏi "valid episodes". Nếu muốn tách lỗi adapter khỏi lỗi hạ tầng thì cần thêm category, hiện chưa có trong danh sách của file nhiệm vụ.
6. **Mô tả ngắn** đã chỉnh hai dòng so với gợi ý (mục 4.2) và cần người đọc lại.

## 9. Chưa làm trong bản này

* Nhiệm vụ 3: log đầy đủ mục 5.1 (`prob_sum`, `argmax`, `confidence_top1`, `margin_top1_top2`, entropy, phân bố action theo vị trí bước, số episode có chuỗi action giống hệt nhau), bộ probe, `routerlab probe`, calibration, kiểm tra độ nhạy thứ tự/tên option, và kết luận về `parallel_layout` trong `laya/agent.py`.
* Chạy dev100 (smoke Modal đã chạy) và `LAYA_V7_DEV_REPORT_VI.md`. Không chạy JEV, Luna, GPT-6 Sol hoặc tập test khi chưa có đồng ý.
