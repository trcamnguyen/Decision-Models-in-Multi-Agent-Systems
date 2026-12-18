# Kế hoạch triển khai Jev-LiteMAS Core

> Bản lưu theo giai đoạn. Các đường dẫn trace nội bộ đã lược bỏ. Xem [báo cáo tổng hợp](TAU2_DEVELOPMENT_REPORT_VI.md) và [hướng dẫn bản công khai](TAU2_REPRODUCTION_VI.md).

1. Kiểm tra hash Single, protocol và 54 ID bằng runner đã đóng băng. Dùng thư mục mới trong runs/tau2_global. Không sửa tham chiếu. Kiểm tra số dư và trần chi tiêu.
2. Cài actor riêng dựa trên τ² native và adapter Decisions. Tách chọn vai, sàng lọc và LLM phản biện. Dùng view V3.1, tập 19 tool ghi V3.2, log cả proposal bị bác. Đảm bảo không thêm cuộc hội thoại giả.
3. Kiểm thử offline các nhánh STOP, đọc trực tiếp, PASS, ACCEPT, sửa rồi sàng lọc lại, hết hạn sửa, lỗi định dạng và bảo mật ngữ cảnh. So khớp version và danh sách task.
4. Chạy theo thứ tự đã khóa. Pilot54 gồm cả các ca đầu dùng kiểm tra runtime. Dùng checkpoint từng episode, dừng nhận task khi dự trữ thấp hoặc lỗi hệ thống lặp. Không thuê thêm GPU, không thay đổi thời gian scale-down. Giữ dự phòng cho 300 giây sau lượt cuối.
5. Đối chiếu kết quả, kiểm tra ID, phiên bản, trace, tool call trước và sau review, chi phí và các cặp khác điểm. Lưu báo cáo tiếng Việt và CSV. Không mở rộng tập hoặc chạy lại baseline.

## Kiểm tra và chạy trên Windows

Từ thư mục gốc ChatDev, dùng môi trường τ² đã cài cho Global Single. Các lệnh sau không gọi inference. Lệnh audit tạo lại báo cáo máy đọc được từ dữ liệu đã lưu, cần đủ 54 kết quả và phép kiểm tra 55 bản nháp.

```powershell
$env:TAU2_ROOT = (Resolve-Path '..\tau2-bench').Path
$env:PYTHONPATH = (Resolve-Path routerlab/src).Path
$env:PYTHONUTF8 = '1'
$env:LITELLM_LOCAL_MODEL_COST_MAP = 'True'
$env:LOGURU_LEVEL = 'CRITICAL'
$py = Join-Path $env:TAU2_ROOT '.venv\Scripts\python.exe'
& $py -B routerlab/tests/test_tau2_jev_litemas.py -v
& $py -B routerlab/scripts/run_tau2_jev_litemas.py
& $py -B routerlab/scripts/check_tau2_jev_order.py
& $py -B routerlab/scripts/audit_tau2_jev_litemas.py
```

Các lệnh đã dùng để chạy thật được liệt kê dưới đây. Cần khóa OpenRouter, token Modal và endpoint đã triển khai. Kiểm tra số dư trước khi chạy. Không xóa kết quả đã chấm. Cơ chế dự trữ là ngưỡng ngừng nhận thêm việc dựa trên số dư có độ trễ, không phải hạn mức cứng của nhà cung cấp. Probe và khôi phục có kiểm tra số dư riêng. Chỉ chạy khôi phục sau khi task liên quan đã dừng.

```powershell
& $py -B -u routerlab/scripts/run_tau2_jev_litemas.py --run --jobs 5
& $py -B -u routerlab/scripts/probe_tau2_jev_litemas.py --run
& $py -B -u routerlab/scripts/rescore_tau2_jev_litemas.py
& $py -B -u routerlab/scripts/resume_tau2_jev_litemas.py
```

[Actor](../src/routerlab/tau2_jev_litemas.py) · [Runner](../scripts/run_tau2_jev_litemas.py) · [Kiểm thử](../tests/test_tau2_jev_litemas.py) · [Báo cáo](TAU2_JEV_LITEMAS_RESULTS_VI.md)
