# Kiểm tra lại kết quả seed 42

## Tạo lại bảng từ phiếu

Từ thư mục routerlab, dùng Python 3.11 trở lên với NumPy. Không cần khóa API hay kết nối dịch vụ. Lệnh dưới đây chỉ tính lại số liệu từ nhãn đã chốt và tạo lại CSV trong thư mục báo cáo.

```powershell
$env:PYTHONPATH = "src;scripts"
python -B scripts/thesis_ai_s42.py
python -B -m pytest -q tests/test_thesis_ai_s42.py
```

Kiểm tra đầu ra gồm 6.227 cặp task và cấu hình ETP, 48 ô, 110 phép thử chính, hai phép thử thăm dò về backbone và hai hàng Strict bổ sung. Đầu vào gồm [nhãn đã phân xử](ratings.csv), [API-Bank tại commit 9b866a2](bank_snapshot_9b866a2.csv), [mốc RQ2](../rq2_s42/units.csv), [ma trận ToolSandbox](../ts_complete_s42/matrix.csv) và [nhãn ToolSandbox](../ts_complete_s42/ai_episodes.csv). Mã kiểm tra trùng lặp, nhãn ngoài miền, thiếu cặp, sai mã băm so với mốc trước và tổng từng ô.

Trong matrix.csv, passed và rate là điểm hiện hành. previous_passed là số sơ bộ khi có, original_status bảo toàn trạng thái nguồn của ma trận đầu vào. historical_passed lưu các mốc chạy cũ. observed_usd_total là phí quan sát được cho lần đánh giá. paid_usd_total bảo toàn độ phủ của tập dữ liệu ghép cặp trước đó. Không dùng số 0 thay cho phần còn thiếu. contrasts.csv dùng bên phải trừ bên trái, cột delta có đơn vị tỷ lệ. Nhân 100 để đọc theo điểm phần trăm.

## Phạm vi mã nguồn và kiểm thử

Nhánh tổng hợp kế thừa nhánh API-Bank. Với bản tải mới, kiểm tra dấu vết của bản công bố cũ bằng hai lệnh sau. Lệnh đầu tái tạo tệp phân công cũ đã được bỏ qua trong Git. Đây là một phần của khóa v2 lịch sử, tách khỏi bộ phiếu AI mới.

```powershell
python -B scripts/prepare_apibank_snapshot.py
python -B scripts/verify_apibank_results.py
```

Để kiểm thử môi trường đầy đủ, xem [API-Bank](../../APIBANK_VI.md) và [ToolSandbox](../../docs/TOOL_SANDBOX_RUN_GUIDE_VI.md). Các kiểm thử dùng SkillOrchestra cần [mã nguồn upstream](https://github.com/jiayuww/SkillOrchestra) tại .codex-tmp/SkillOrchestra ở gốc repo, revision be0603bc29f4656a1c301c2a5d78dc6f1d7a5bd4. Không đưa bản sao thư viện này vào repo. Tập kiểm thử của hai benchmark không gồm test_litemas_tau2.py.

## Thẩm định từ dữ liệu gốc

[Công cụ tạo phiếu API-Bank](../../scripts/bank_blind_s42.py) có ba bước seal, adjudicate và resolve. [ToolSandbox](../../scripts/ts_blind_s42.py) có quy trình tương tự. Bước seal cần các trace giữ riêng, kể cả hai ô API-Bank nằm ở checkout paper-apibank. Bước adjudicate chỉ phát các trường hợp không thống nhất cho bên thứ ba. Bước resolve kiểm tra đúng mã và khóa phiếu trước khi ghép lại. Có thể dùng tùy chọn --export-ratings của script tổng hợp để kết xuất lại từ các bảng lý do đã phân xử.

Thư mục scripts/review_s42 lưu các tiện ích hai bên chấm từng dùng với dữ liệu mù, có điều chỉnh đường dẫn để bỏ tên thư mục cục bộ. Chúng phụ thuộc thứ tự hồ sơ gốc và các quyết định theo nhóm mẫu của đợt này. Không dùng lại chỉ số dòng hoặc mã phiếu cũ khi xáo lại tập. Lý do phân xử được lưu trong hai bảng audit. [Biên nhận API-Bank](bank_receipt.json) và [biên nhận ToolSandbox](../ts_complete_s42/review_receipt.json) là mã băm của bộ gốc.

Mã nguồn tổng hợp và các bảng đã công bố cho phép tính lại thống kê. Để chấm mù từ đầu cần có nhật ký cục bộ. Không công bố khóa truy cập, cơ sở dữ liệu tính phí, bảng ghép mã riêng, bộ prompt và phản hồi thô. Bản Git của bảng lý do ToolSandbox đã ẩn số điện thoại mô phỏng.
