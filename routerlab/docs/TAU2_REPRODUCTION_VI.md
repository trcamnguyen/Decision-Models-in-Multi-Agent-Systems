# Kiểm tra và chạy τ²-Bench

Chạy các lệnh PowerShell từ thư mục gốc nhánh `codex/tau2-bench`. Nhánh kế thừa RouterLab từ `codex/toolsandbox-dynamic-routing` để dùng chung cấu hình và bộ gọi decision model. [Báo cáo phát triển](TAU2_DEVELOPMENT_REPORT_VI.md) mô tả cách đọc kết quả.

## 1. Kiểm tra kết quả đã công bố

Chạy `python -B routerlab/scripts/verify_tau2_published.py` để đối chiếu [Global200](TAU2_GLOBAL200_RESULTS_VI.md) và [V4 đã tạm dừng](TAU2_V4_RESULTS_VI.md). Kết quả dự kiến là Single 142, Jev-LiteMAS 156 trên 200 task, V4 39 trên Pilot54. Các bước dưới đây giữ nguyên hướng dẫn cho Pilot54 ban đầu. Cấu hình Core của Pilot54 dùng cách chuyển feedback cũ.

Sau bước thiết lập môi trường native ở mục 2, chạy `& $py -B routerlab/scripts/run_tau2_global200.py` để kiểm tra 200 task, 400 lượt theo cặp. Lệnh mặc định không gọi API. Bản công khai dựng protocol từ mã hiện có và manifest khi không có protocol nội bộ. Với `--run`, runner gọi dịch vụ tính phí. Phải thiết lập trước `TAU2_MODAL_WORKSPACE`, `MODAL_PROXY_TOKEN`, `OPENROUTER_API_KEY` và triển khai [Qwen trên L4](TAU2_QWEN_L4_VI.md). Mỗi thư mục kết quả chỉ dùng một protocol. Tránh ghép checkpoint cũ có hash khác vào bản công khai.

Các script phát lại và kiểm toán trace lịch sử cần dữ liệu cục bộ trong `routerlab/runs/`. Kho này chỉ công bố bảng rút gọn. Hai lệnh verify không cần thư mục đó.


Với Python 3.10 trở lên, không cần tải simulator, cài thư viện hay cấu hình tài khoản.

```powershell
python -B routerlab/scripts/verify_tau2_report.py
```

Kết quả mong đợi theo thứ tự Single, V1, V2 Shared, V3, V3.1, V3.2, Core là 40, 39, 34, 41, 43, 40, 37. Script kiểm tra [dữ liệu rút gọn](../reports/tau2/README.md), in kết quả ghép cặp và kết thúc bằng `OK`. Nó không chạy lại evaluator.

## 2. Kiểm tra môi trường native cho Pilot54

Cần Git, uv và quyền tải mã nguồn cùng các gói phụ thuộc. Lệnh setup dùng Python 3.12 và `uv sync --locked` với [revision đã ghim](https://github.com/sierra-research/tau2-bench/tree/ac0d50e8897c12788a52b16cf57cc1d148715637). Thư mục mặc định của simulator nằm cạnh repo này. Có thể chỉ định `-Tau2Root` khác, đồng thời điều chỉnh `TAU2_ROOT`. Setup từ chối ghi đè checkout khác revision. Giữ nguyên byte của tệp khóa baseline khi tải repo.

```powershell
Push-Location
try {
    .\routerlab\scripts\run_telecom_pilot_windows.ps1 -Stage setup
} finally {
    Pop-Location
}
$env:TAU2_ROOT = (Resolve-Path '..\tau2-bench').Path
$env:TAU2_DATA_DIR = Join-Path $env:TAU2_ROOT 'data'
$env:PYTHONPATH = (Resolve-Path 'routerlab/src').Path
$env:PYTHONUTF8 = '1'
$env:LITELLM_LOCAL_MODEL_COST_MAP = 'True'
$env:LOGURU_LEVEL = 'CRITICAL'
$py = Join-Path $env:TAU2_ROOT '.venv\Scripts\python.exe'
& $py -B routerlab/scripts/run_tau2_pilot54.py --arm core
```

Khi chưa có kết quả, dòng cuối dự kiến là `core pending 54 of 54`. Bỏ `--run` để kiểm tra ID, thứ tự, tập công cụ và protocol mà không gọi model. Riêng script Telecom PowerShell mặc định là pilot có phí, vì vậy hãy ghi rõ `-Stage setup` khi cài đặt.

Để chạy kiểm thử, dùng pytest trong môi trường native. Có thể cài pytest ở thư mục riêng bằng uv để giữ nguyên môi trường khóa.

```powershell
$deps = Join-Path $env:TEMP 'routerlab-tau2-pytest'
uv pip install --python $py --target $deps pytest
$env:PYTHONPATH += ";$deps"
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
& $py -B -m pytest -q -p no:cacheprovider -rs routerlab/tests/test_telecom.py (Get-ChildItem routerlab/tests/test_tau2*.py | ForEach-Object { $_.FullName })
```

Bản công khai có 44 kiểm thử chạy được và 3 kiểm thử cần kho trace gốc sẽ tự bỏ qua. Ba kiểm thử này đối chiếu khóa Single, dữ liệu V1 và tham chiếu V1–V3.1.

## 3. Chạy mới khi đã có ngân sách

**Các lệnh dưới đây có thể phát sinh phí GPU và API.** Cần môi trường Modal CLI đã xác thực, proxy token cho dịch vụ có xác thực và OpenRouter có quyền gọi các model tương ứng. Thiết lập `TAU2_MODAL_WORKSPACE` bằng slug workspace trước khi khởi động Python. Cấp `MODAL_PROXY_TOKEN` và `OPENROUTER_API_KEY` bằng biến môi trường cục bộ. Không đưa giá trị thật vào Git.

```powershell
$env:TELECOM_SLM = 'qwen35-2b'
modal deploy routerlab/deploy/modal_telecom_slm.py
& $py -B routerlab/scripts/run_tau2_pilot54.py --arm core --limit 1 --run
```

Đối chiếu URL triển khai với [cách tạo endpoint](../src/routerlab/telecom/endpoints.py) trước khi chạy. Cấu hình dùng hậu tố `us-east.modal.run`. Nếu Modal cấp tên khác, điều chỉnh hàm tạo URL cho dịch vụ của mình. Caller và Reviewer Core dùng DeepSeek V4.1 Flash 1214 qua Together. Các model chấm điểm và tham số được khai báo trong [runner Single](../scripts/run_tau2_global_single.py). Khả năng phục vụ và giá phụ thuộc thời điểm chạy.

Runner công khai hỗ trợ `single`, `v1`, `v2` (Shared), `v3`, `v31`, `v32`, `core`. Bỏ `--limit 1` để chạy đủ 54 ID với một cấu hình. Runner chạy tuần tự, kiểm tra protocol và bỏ qua ID đã có `result.json` trong `routerlab/runs/tau2_reproduction/<arm>`. Xem lại lỗi chưa chấm trước khi tiếp tục. Không dùng kết quả mới để ghi đè dữ liệu đã công bố.

Các script lịch sử như `run_tau2_jev_litemas.py`, `resume_*`, `audit_*` và các lệnh trong tài liệu từng giai đoạn có thể yêu cầu cấu trúc thư mục, hash mã cũ hoặc trace chưa công bố. [Runner mới](../scripts/run_tau2_pilot54.py) dùng chung hàm chạy episode và manifest, lưu protocol riêng. Không cam kết cùng thời gian, token hoặc điểm khi chạy lại. Việc xuất bản đã kiểm tra offline, chưa gọi dịch vụ trả phí từ bản clone này.
