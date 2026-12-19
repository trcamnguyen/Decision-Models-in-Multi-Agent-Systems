# Biên bản đóng băng LiteMAS v1

**Đã khóa phương pháp và mã framework trong workspace.** [Giao thức](LITEMAS_RESEARCH_V1_VI.md) · [Thiết kế](LITEMAS_FRAMEWORK_V1_VI.md) · [Kế hoạch](LITEMAS_IMPLEMENTATION_V1_VI.md) · [Đặc tả](../configs/litemas/v1.json) · [Khóa 59 tệp](../configs/litemas/v1.lock.json).

Đã chạy kiểm thử ngoại tuyến với ba môi trường Python. Không gửi yêu cầu inference, không chạy đợt chấm chính thức, không sửa scorer hay chạy lại các mẫu test. Không cộng trùng các lần chạy lại cùng bộ kiểm thử.

| Môi trường | Kiểm thử đạt | Phạm vi |
|---|---:|---|
| API-Bank và lõi | 84 | Session, chữ ký, lựa chọn hữu hạn, ba mode, ràng buộc release và regression API-Bank |
| ToolSandbox | 79 | Worker, feedback riêng, giới hạn sửa, current_state_v3, cap-7, regression native và workflow |
| τ²-Bench | 17 | Tin nhắn native, Global Dual, lệnh đọc/ghi, duyệt, sửa, rút bản nháp và giao feedback prerequisite |
| **Tổng** | **180** | **17 test mới và 163 test hồi quy** |

- Cả 9 cặp benchmark × mode đã qua kiểm tra nạp hàm bằng `prepare`. Kịch bản mới dùng phản hồi mô phỏng. ToolSandbox dùng môi trường giả lập trong kiểm thử v1 và chạy bộ regression của dự án. τ² dùng lớp message và profile thật với model giả lập. Chưa đo hiệu năng trên dịch vụ thật.
- Đã kiểm tra phát hiện sửa tệp và thêm module ngoài danh mục trong bản sao tạm. Khóa dùng SHA-256 sau chuẩn hóa CRLF thành LF. Đây là kiểm tra thay đổi nội dung so với manifest lưu trong workspace. Không khóa gói phụ thuộc bên ngoài hay nhà cung cấp.
- ToolSandbox đã cài ở revision `c8571d7854316d2e1c5f288e59fe1e34e53f6dd1`, τ² ở `ac0d50e8897c12788a52b16cf57cc1d148715637`. Bộ ToolSandbox có một cảnh báo tương thích tương lai từ holidays 0.51.
- Đối chiếu 100 episode LiteMAS và 100 episode Progress trong Train-100, lần lượt 1.371 và 1.571 quyết định. Xác minh mã băm trace, đối chiếu trạng thái, phát lại đầu ra đã lưu và kiểm tra tất cả hành động, câu trả lời, lý do dừng và proxy. Khớp khi giữ lựa chọn cũ. 189 trạng thái Progress đổi từ false thành null ở trường previous_execution_failed với Finish hoặc bản không phân tích được. [Script](../scripts/check_litemas_replay.py) chỉ cho phép khác biệt đó. Không thể suy từ replay rằng model sẽ giữ lựa chọn nếu nhận đầu vào v1 mới.
- Chưa tái sử dụng điểm pilot làm điểm v1. Việc quyết định danh sách model, chi phí, quyền truy cập, seed và nhóm task cụ thể thuộc protocol từng đợt chạy. Runner cũ không tự chuyển sang v1. Dùng điểm vào [frozen.prepare](../src/routerlab/litemas/frozen.py) và lưu trace tương ứng. Khóa ba manifest dữ liệu tham chiếu, không tự xác minh danh sách task thực sự được runner đưa vào, model thực trả hoặc bộ luật chấm của dịch vụ ngoài.

## Cách kiểm tra lại

Từ thư mục routerlab trên máy hiện tại. Các lệnh dưới đây chỉ kiểm tra cục bộ.

```powershell
$env:PYTHONUTF8 = '1'
$env:PYTHONPATH = 'src;scripts;tests'
$env:TAU2_ROOT = '../../tau2-bench'
$env:LITELLM_LOCAL_MODEL_COST_MAP = 'True'
$env:LOGURU_LEVEL = 'CRITICAL'
$api = 'runs/apibank/venv/Scripts/python.exe'
$ts = '../.codex-tmp/toolsandbox-native/Scripts/python.exe'
$tau = Join-Path $env:TAU2_ROOT '.venv/Scripts/python.exe'
& $api -B scripts/verify_litemas_v1.py --benchmark apibank
& $ts -B scripts/verify_litemas_v1.py --benchmark toolsandbox
& $tau -B scripts/verify_litemas_v1.py --benchmark tau2
& $api -B -m pytest -q -p no:cacheprovider tests/test_litemas_core.py (Get-ChildItem tests/test_apibank*.py).FullName
& $ts -B -m pytest -q -p no:cacheprovider tests/test_litemas_toolsandbox.py tests/test_toolsandbox.py tests/test_toolsandbox_current_state.py tests/test_toolsandbox_native.py
& $tau -B -m unittest test_litemas_tau2 test_tau2_jev_litemas
& $api -B scripts/check_litemas_replay.py
```

Replay cần thư mục trace Train-100 cục bộ. Lệnh xác minh khóa mặc định không cần các trace đó.
