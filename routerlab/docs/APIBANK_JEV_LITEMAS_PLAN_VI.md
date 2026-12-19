# Kế hoạch triển khai API-Bank

> Tài liệu giai đoạn trước. Xem [báo cáo ETP trên 242 nhiệm vụ](../reports/apibank/README.md) và [hướng dẫn hiện tại](../APIBANK_VI.md). Một số tệp kết quả trung gian chỉ lưu trong kho nội bộ.

[Thiết kế](APIBANK_JEV_LITEMAS_DESIGN_VI.md) · [Mã nguồn](../src/routerlab/apibank)

| Bước | Sản phẩm | Điều kiện kiểm tra |
|---|---|---|
| 1. Cố định dữ liệu | SHA repo, Level 3, MiniLM, manifest seed 42 | 150 episode duy nhất, đếm từ dữ liệu, giữ nguyên thứ tự |
| 2. Tách input và scorer | Prefix, catalog, parser và checker gốc | Không lộ nhãn hay response tương lai. Thử tên sai, tham số sai, replay tham chiếu và phân loại lỗi |
| 3. Dựng workflow | Pool, hai contract Jev, reviewer, budget, single, fixed, route_only | Test chuyển vai có nội dung, PASS khác STOP, sửa cùng tác giả, kiểm tra lại, cạn ngân sách |
| 4. Chạy | CLI, trace theo điểm, protocol bất biến, tổng hợp | Mặc định offline. Bật trả phí riêng, giới hạn chi, resume bỏ qua điểm đã chấm, tách USD và token |
| 5. Xác minh | Unit test, replay toàn bộ, smoke ba level với model thật | Báo coverage, điểm, call, độ trễ, chi phí và giới hạn. Không tối ưu theo smoke |
| 6. Mở rộng nghiên cứu | Chạy cả bốn nhánh trên cùng manifest khi có ngân sách | Kiểm tra ID và protocol, phân tích cặp, đọc trace lỗi, báo cả những điểm checker bác tham chiếu |

Ngưỡng dừng kỹ thuật là sai revision, lộ dữ liệu, thiếu dependency hoặc hết hạn mức chi. Giữ nguyên kết quả sai của model. Chạy lại lỗi hạ tầng sau khi xác định nguyên nhân. Không dùng kết quả replay làm baseline.

## Hướng dẫn chạy lại trên Windows

Từ thư mục routerlab, dùng Python 3.11 của môi trường Conda routerlab. Trên máy này đã tạo venv và tải dữ liệu trong runs/apibank. Có thể bỏ qua khối cài đặt khi chạy lại tại đây.

```powershell
$base = "$HOME\miniconda3\envs\routerlab\python.exe"
& $base -m venv --system-site-packages runs/apibank/venv
$py = (Resolve-Path runs/apibank/venv/Scripts/python.exe).Path
& $py -m pip install -r configs/apibank/requirements.txt
```

Chuẩn bị và kiểm tra. Lần đầu setup cần mạng để lấy bản sparse checkout của DAMO-ConvAI, Level 3, MiniLM và punkt_tab. Chạy một tiến trình mỗi thư mục kết quả vì checker gốc dùng đường dẫn tương đối và ghi checkpoint theo điểm.

```powershell
$env:PYTHONUTF8 = "1"
$env:PYTHONPATH = (Resolve-Path src).Path
$py = (Resolve-Path runs/apibank/venv/Scripts/python.exe).Path
& $py scripts/setup_apibank.py
& $py -m routerlab.apibank plan --full
& $py -m pytest tests/test_apibank_jev.py tests/test_apibank_scorer.py -q
& $py scripts/check_apibank_legacy.py
& $py scripts/validate_apibank.py
& $py -m routerlab.apibank replay --full --tag validated_reference
```

[Kiểm định scorer](APIBANK_SCORER_AUDIT_VI.md) thay thế giao thức chấm ban đầu. Dùng `--scorer legacy` với plan hoặc replay và tag mới để đối chiếu 150 episode gốc. Mặc định `validated-v1` dùng 123 episode khi bật `--full`. Kiểm tra report.json trước khi gọi model. Nếu thay đổi scorer, tập con, dependency hoặc dữ liệu, chạy lại kiểm định. Khi đổi code cần tag mới để giữ bằng chứng cũ.

Các lệnh trả phí sau chỉ dành cho lần chạy mới khi đã quyết định tiếp tục. Dùng OPENROUTER_API_KEY từ môi trường hoặc routerlab/.env. Tag mặc định là validated_smoke. Không trộn với smoke lịch sử. Mức chi dưới đây chỉ dành cho smoke.

```powershell
& $py -m routerlab.apibank jev --run --limit-usd 0.012
foreach ($mode in @("single", "fixed", "route_only")) {
    & $py -m routerlab.apibank $mode --run --limit-usd 0.004
}
& $py scripts/audit_apibank.py --tag validated_smoke
```

- Mặc định lấy ba episode đầu theo từng level và B=6. Các giá trị --budget hợp lệ gồm 2, 3, 4, 6. Mỗi nhánh có ngưỡng chi riêng, dùng số dư ban đầu của tag và giữ lại ít nhất 0,16 USD theo quy ước pilot τ². Đây là kiểm tra trước request, có thể vượt ngưỡng khi nhà cung cấp cập nhật chậm. Nếu dịch vụ báo lỗi, xem thư mục errors trước khi tiếp tục. Báo cáo tài nguyên chỉ cộng các trajectory đã chấm, không cộng lần chạy hỏng.
- Mỗi tag có protocol.json theo nhánh, trace từng điểm và summary.json. Audit chỉ chạy khi đủ bốn nhánh, so khớp protocol và input ban đầu rồi tạo paired.csv và comparison.json. Không chia sẻ nguyên trace nếu chưa kiểm tra thông tin tài khoản mô phỏng trong benchmark.
- Cấu hình này giữ model reviewer của τ² nhưng cho OpenRouter chọn provider. Qwen và reviewer tắt reasoning, temperature 0, tối đa 512 token sinh mỗi request. Model Jev thực tế ở smoke trả về typesafe/jev-1.13-20260917. Native dùng MiniLM cục bộ, cache embedding từng chuỗi. ToolManager vẫn khởi tạo lại ở mỗi điểm. Việc loại hai API online cho phép dùng googletrans 4.0.2 chỉ để nạp module.
- [Kết quả đã kiểm tra](APIBANK_JEV_LITEMAS_RESULTS_VI.md) ghi nhận sai khác giữa replay và dữ liệu, các luồng review và chi phí.
