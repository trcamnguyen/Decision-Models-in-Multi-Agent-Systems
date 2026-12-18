# τ²-Bench Telecom — RouterLab harness v1

> Bản lưu theo giai đoạn. Các đường dẫn trace nội bộ đã lược bỏ. Xem [báo cáo tổng hợp](TAU2_DEVELOPMENT_REPORT_VI.md) và [hướng dẫn bản công khai](TAU2_REPRODUCTION_VI.md).

## Scope và điều kiện thực nghiệm

- Dùng **Telecom, English, text-v1**, dual-control: assistant và user simulator có tool riêng. Không dùng voice, solo-mode, hay ground-truth agent.
- Pin mã nguồn [tau2-bench](https://github.com/sierra-research/tau2-bench/tree/ac0d50e8897c12788a52b16cf57cc1d148715637) tại commit `ac0d50e8897c12788a52b16cf57cc1d148715637`, frame `regional-release-data-v16`, official subset 50 task. Native preset resolver xác minh binding/artifact và chọn bản English đã review.
- `manifests/telecom_text_v1_full50_s42.json` là toàn bộ 50 task; `telecom_text_v1_pilot24_s42.json` là subset 24 task chọn phân tầng theo nhóm issue/persona (seed 42). Pilot nằm trong full50: nếu dùng pilot để sửa prompt/harness, không gọi kết quả full50 là held-out xác nhận.
- Cùng Qwen3.5-9B (OpenRouter) cho executor ở cả ba cấu hình. Native user simulator dùng một cấu hình Qwen3.5-9B cố định. Đây là điều kiện nghiên cứu nội bộ, không phải điều kiện user mặc định gpt-5.5 của leaderboard text-v1. Judge giữ mặc định chính thức.
- 1 trial/task, seed 42, tối đa 200 native steps, 10 lỗi tool liên tiếp, 900 giây/episode. Một assistant dispatch thực hiện tối đa một assistant tool call hoặc một message. Router calls không tiêu tốn native steps, nhưng có chi phí và độ trễ riêng. Đây là so sánh cùng ngân sách tương tác, **không phải equal-inference-cost**.
- Sau hai smoke bị lỗi trộn lời nhắn và tool, cả ba YAML dùng `worker.mixed_response: tool_only`. Worker yêu cầu `parallel_tool_calls=false` và nhắc model gọi tool không kèm lời nhắn. Nếu Qwen vẫn sinh text kèm đúng một tool, adapter chỉ gửi tool qua bộ kiểm tra quyền và định dạng. Text này không đến caller, lịch sử chung hoặc router. Trace đánh dấu `omitted_tool_text`, metrics đếm số lượt và chi phí vẫn tính trọn phản hồi. Nhiều tool, sai quyền, sai định dạng vẫn là lỗi. Nếu bỏ tùy chọn, mặc định `reject` từ chối cả phản hồi trộn. Giữ nguyên user simulator và evaluator của τ².

Sau khi gặp HTTP 502 từ OpenRouter trong smoke, cả worker và caller dùng `num_retries: 2` của LiteLLM. Tham số này áp dụng trong một lần gọi model. Số trial vẫn là 1, không lấy mẫu lại khi model trả lời sai hoặc vi phạm giao thức. Số calls và chi phí tổng hợp phản ánh các lượt model trong checkpoint cuối cùng, không bao gồm mọi lần thử HTTP hoặc các checkpoint lỗi hạ tầng đã được thay thế.

## Agent pool

| Role | Năng lực | Tool riêng ngoài đọc thông tin / escalation |
|---|---|---|
| Account Line Specialist | Tài khoản, line, suspension, roaming | suspend_line, resume_line, enable_roaming, disable_roaming; đọc bill/usage |
| Billing Data Specialist | Hóa đơn, data quota, nạp data, hướng dẫn payment | get_bills_for_customer, get_data_usage, send_payment_request, refuel_data |
| Network Connectivity Specialist | SIM, airplane mode, signal, network mode | Hướng dẫn caller thao tác trên điện thoại; không có tool điện thoại |
| Mobile Data MMS Specialist | Mobile data, MMS, APN, VPN, Wi-Fi, data saver | get_data_usage; hướng dẫn caller thao tác trên điện thoại |

Cả bốn role có quyền đọc định danh/chi tiết cần thiết theo official policy, và escalation; chính sách miền và whitelist luôn áp dụng. Single agent có union 13 assistant tool. Caller giữ quyền điều khiển thiết bị qua native user tools; router/worker không được dùng chúng.

## Các cấu hình đối chứng

| Config | Quy tắc chọn |
|---|---|
| full50_single.yaml | Một generalist, tất cả 13 assistant tool |
| full50_fixed.yaml | Bốn specialist, round-robin theo assistant turn, không dùng state để chọn role |
| full50_jev.yaml | JEV typed decision (OpenRouter) chọn một specialist hoặc STOP mỗi assistant turn |

Router không tự tạo tool call hoặc lời đáp. Nó có thể chọn cùng role nhiều bước, đổi role hoặc STOP. Worker trả một hành động native. Official orchestrator giao tiếp với user và environment, rồi quan sát mới quay lại policy. Nếu user kết thúc, không dispatch thêm. STOP chỉ kết thúc lượt tham gia assistant, không có nghĩa là task pass.

## State / handoff và chống leakage

Public state gồm hội thoại đã thấy, tool result assistant đã nhận, pending operation theo cặp tool + arguments, recent events, role trước, số lượt và role cards. User báo thao tác thành công/thất bại qua hội thoại; không đọc phone state riêng. Executor nhận toàn bộ lịch sử public đã tái tạo thành native messages; router nhận projection có giới hạn độ dài. Không cung cấp canonical ID, initial hidden state, resolution actions, evaluation criteria, private user-side tools, hoặc reward. Tool result chỉ được xem là đã thực hiện nếu không lỗi và execution_status=executed; không tự suy diễn goal đã hoàn thành.

Canonical ID có thể chứa đáp án fault; vì vậy chỉ manifest/protocol/private results chứa canonical ID. Public trace dùng telecom-NNN. Các file private và log upstream có thể chứa đầy đủ scenario/reference: không feed chúng vào model hoặc publish chung với traces.

## Scoring và artifacts

Native `run_simulation(..., EvaluationType.ALL)` với official communication scorer, môi trường replay native. Pass = official reward 1.0; protocol failure trước khi native evaluation được tính thất bại riêng, không bịa official reward. Infrastructure/evaluator unavailable được tách và tạm dừng để sửa, không thay bằng task fail. Báo cáo cả tỷ lệ pass trên valid episodes và official-only pass rate.

`runs/telecom/<single|fixed|jev>/<run-id>/`:

- `protocol.json`: freeze config + manifest + code hash + upstream runtime (private).
- `episodes/telecom-NNN/result.json`: checkpoint atomic mỗi episode, chứa public và private; resume giữ lại kết quả hoàn tất.
- `public_trace.jsonl`: routing decisions, reason mã lỗi, observed state, action/tool, calls/tokens/cost.
- `private_eval.jsonl`: native simulation, official reward, evaluation details và canonical ID.
- `metrics.json`: success, reward, invalid/infrastructure failures, role-switch counts, native/worker/router/caller calls, tokens, duration, reported costs. Cost không được provider báo đầy đủ phải coi là unknown; không gọi đó là zero-cost.

LiteLLM trong bản pin có thể trả `0.0` khi thiếu bảng giá. Với worker và caller, RouterLab đọc `usage.cost` hoặc `usage.cost_usd` từ phản hồi provider. Nếu thiếu giá ở bất kỳ lượt nào của một bên, chi phí của bên đó trong episode là `null`. Tổng chỉ bao gồm các episode có giá và đi cùng `episodes_with_value`. Giá trong bản ghi native gốc được giữ nguyên để đối chiếu.

## Setup (Windows PowerShell)

Script tự động (chạy từ một PowerShell có kết nối mạng):

```powershell
Set-Location .\routerlab
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/run_telecom_pilot_windows.ps1
```

Script kiểm tra pinned checkout, cài locked environment, preflight cả ba policy,
chạy smoke (một task trong pilot), chỉ tiếp tục pilot24 khi mọi smoke đã được
native evaluator chấm, rồi xuất paired comparison. Có thể dùng
`-Stage setup` hoặc `-Stage smoke` để dừng sớm. Chạy lại cùng script sẽ resume
run có protocol.json; thêm `-RetryInfrastructure` nếu cần thử lại lỗi hạ tầng.
Không tự đổi revision hoặc xóa một checkout có sẵn.

Nếu môi trường `.venv` native đã được cài từ `uv sync --locked`, có thể dùng
`-UseExistingRuntime` để chạy trực tiếp Python của checkout, không đồng bộ lại
môi trường. Script vẫn xác minh commit và chạy native preflight. Runner bật
`PYTHONUTF8=1` để đọc dữ liệu Unicode chính thức trên Windows.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/run_telecom_pilot_windows.ps1 -UseExistingRuntime -RetryInfrastructure
```

Thêm `-Jobs 6` để chạy tối đa 6 episode pilot độc lập trong các tiến trình riêng (mặc định 1, tối đa 8). Preflight và smoke vẫn chạy tuần tự. Tiến trình chính ghi checkpoint theo episode và tổng hợp theo thứ tự manifest. Khi gặp lỗi hạ tầng, runner ngừng cấp việc mới, chờ các episode đã bắt đầu ghi xong rồi thoát với mã lỗi. `wall_time_seconds` trong metrics là tổng số giây của các episode, có thể lớn hơn thời gian thực khi chạy song song. Script ẩn log debug riêng tư của upstream theo mặc định.

Chạy từ repo routerlab. Clone upstream vào một thư mục **ngoài repo ChatDev** (đổi đường dẫn nếu cần); giữ LF để hash release không khác trên Windows.

```powershell
Set-Location .\routerlab
git clone -c core.autocrlf=false https://github.com/sierra-research/tau2-bench.git ..\..\tau2-bench
$env:TAU2_ROOT = "..\..\tau2-bench"
git -C $env:TAU2_ROOT checkout ac0d50e8897c12788a52b16cf57cc1d148715637
uv sync --project $env:TAU2_ROOT --locked --python 3.12
$env:TAU2_DATA_DIR = Join-Path $env:TAU2_ROOT "data"
$env:PYTHONPATH = (Resolve-Path src).Path
```

Đặt `OPENROUTER_API_KEY` trong `.env` sẵn có hoặc environment. Nếu tập task có semantic communication score/NL assertion, cần credential cho judge chính thức (GPT-5.5 communication, `OPENAI_API_KEY`). Không ghi API key vào YAML. Standalone CLI dùng Python environment upstream, không cần cài cả Torch/ALFWorld/ScienceWorld.

```powershell
function Invoke-Telecom {
    uv run --project $env:TAU2_ROOT --locked python -m routerlab.telecom.cli @args
    if ($LASTEXITCODE -ne 0) { throw "Telecom exited with code $LASTEXITCODE" }
}
Invoke-Telecom preflight --config configs/telecom/full50_single.yaml
Invoke-Telecom preflight --config configs/telecom/full50_jev.yaml
Invoke-Telecom run --config configs/telecom/full50_single.yaml --run-id smoke-single --limit 1
Invoke-Telecom run --config configs/telecom/full50_fixed.yaml --run-id smoke-fixed --limit 1
Invoke-Telecom run --config configs/telecom/full50_jev.yaml --run-id smoke-jev --limit 1
```

Preflight kiểm tra phiên bản, source/data digest, task binding, cấu hình model/key, native objects và assistant/user tool isolation. Không gọi provider. Smoke mới kiểm tra OpenRouter Qwen tools, typed JEV endpoint và native scoring.

## Pilot và full

```powershell
$pilot = "manifests/telecom_text_v1_pilot24_s42.json"
Invoke-Telecom run --config configs/telecom/full50_single.yaml --manifest $pilot --run-id pilot24-single-s42
Invoke-Telecom run --config configs/telecom/full50_fixed.yaml --manifest $pilot --run-id pilot24-fixed-s42
Invoke-Telecom run --config configs/telecom/full50_jev.yaml --manifest $pilot --run-id pilot24-jev-s42
Invoke-Telecom compare --runs runs/telecom/single/pilot24-single-s42 runs/telecom/fixed/pilot24-fixed-s42 runs/telecom/jev/pilot24-jev-s42
```

Full 50: bỏ `--manifest $pilot`, đặt run ID mới. Resume: lặp lại đúng command/config/manifest/limit/run ID, thêm `--resume`; nếu lần trước dừng vì infrastructure error, thêm `--retry-infrastructure`. Không dùng flag đó để thử lại episode thất bại về task/protocol.

Linux: dùng tương tự với `export TAU2_ROOT=/path/to/tau2-bench`, `export TAU2_DATA_DIR="$TAU2_ROOT/data"`, `export PYTHONPATH="$PWD/src"`; thay `Invoke-Telecom` bằng `uv run --project "$TAU2_ROOT" --locked python -m routerlab.telecom.cli`.

## Main300 với checkpoint Pilot24

`manifests/telecom_text_main300_s42.json` là tập tùy chỉnh lấy từ split `full` của Telecom English, một trial/task, seed 42. Giữ nguyên 50 task của preset text-v1 ở vị trí 001–050, thêm 64 task còn lại của Base114 và 186 task ngoài Base114. Các task được ghép theo ID, không dựa vào vị trí trong danh sách native.

Từ thư mục `routerlab`, kiểm tra cả ba policy và checkpoint cũ mà không gọi model:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/run_telecom_pilot_windows.ps1 -UseExistingRuntime -Dataset main300 -Stage preflight
```

Khi cả ba preflight báo `reusable=24`, chạy hoặc resume bằng lệnh sau:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/run_telecom_pilot_windows.ps1 -UseExistingRuntime -Stage main300 -Jobs 6
```

Script dùng `--reuse-pilot runs/telecom/<policy>/pilot24-<policy>-s42` cho cả preflight và run. Khi bắt đầu run, harness sao chép 24 checkpoint đã chấm (gồm cả điểm 0) vào thư mục mới `main300-<policy>-s42`, ghi nguồn và SHA-256 trong `protocol.json`, rồi chạy 276 task còn lại. Không chạy thêm smoke có tính phí. Giữ thư mục pilot gốc để đối chiếu mỗi lần resume. Chỉ thêm `-RetryInfrastructure` khi cần thử lại lỗi hạ tầng của Main300. Kết quả ghép cặp nằm ở `runs/telecom/main300_paired_comparison_s42.json`. Chi phí và số lượt tổng hợp bao gồm cả pilot đã nhập.

Việc nhập chỉ áp dụng cho Pilot24 đã khóa, đúng cấu hình, runtime, task, persona và điểm native. Nếu đổi caller, worker hoặc router, dùng CLI `run` với manifest Main300 và run ID mới, bỏ `--reuse-pilot` để chạy lại đủ 300 task. Không dùng `--resume` của Pilot24 để nối thêm task. Báo cáo rõ Main300 bao gồm 24 task đã dùng trong quá trình phát triển.

## Test

```powershell
python -m pytest tests/test_telecom.py -q
```

Test offline không cần tau2 hay model API. Kiểm tra tích hợp bằng preflight và smoke thật trước pilot. Trên Windows có thể chạy test bằng Python của môi trường Conda `routerlab` với `$env:PYTHONPATH = (Resolve-Path src).Path`.

## References

- [τ²-Bench paper](https://arxiv.org/abs/2506.07982)
- [Official preset source, pinned](https://github.com/sierra-research/tau2-bench/blob/ac0d50e8897c12788a52b16cf57cc1d148715637/src/tau2/runner/presets.py)
- [Official evaluator, pinned](https://github.com/sierra-research/tau2-bench/blob/ac0d50e8897c12788a52b16cf57cc1d148715637/src/tau2/evaluator/evaluator.py)
- [ToolSandbox paper](https://arxiv.org/abs/2408.04682)
- [ToolSandbox repository](https://github.com/apple/ToolSandbox)
