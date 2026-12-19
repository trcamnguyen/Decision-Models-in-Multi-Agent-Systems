# Qwen3.5-2B trên một L4 cho τ²-Bench

[Deployment](../deploy/modal_telecom_slm.py) dùng chung endpoint có xác thực cho Single và Jev-LiteMAS. Chỉ Qwen3.5-2B chuyển sang L4. Giữ BF16, context 65.536, prefix caching, một container tối đa, tối đa 8 yêu cầu đồng thời. Container tự thu hồi sau khoảng 300 giây nhàn rỗi. Không có GPU dự phòng.

## Chạy song song

- Dùng một tiến trình điều phối với 5 episode độc lập đồng thời. Khi một episode kết thúc, nạp ngay episode tiếp theo. Các bước bên trong mỗi hội thoại vẫn chạy tuần tự.
- Single hỗ trợ `--jobs 5` đến `--jobs 8`. Runner [prerequisite trên mẫu phát triển](../scripts/run_tau2_action_feedback.py) đã dùng 5 worker và chỉ nhận 13 ID đã chọn. [Runner Global200](../scripts/run_tau2_global200.py) dùng một hàng đợi chung cho hai phương pháp, mặc định 8 worker. Xem [kết quả 200 cặp](TAU2_GLOBAL200_RESULTS_VI.md).
- Khi có hai hàng đợi độc lập, có thể chia 3+2 worker nếu cả hai runner cho phép. Dùng thư mục kết quả riêng. Ưu tiên chạy liền nhau trong cùng phiên GPU để tránh khởi động lại. Giới hạn 8 áp dụng chung cho endpoint. Tăng số client vượt giới hạn sẽ tạo hàng chờ. Theo dõi lỗi 429 ở caller và reviewer khi tăng tải.
- Đặt `TAU2_MODAL_WORKSPACE` và `MODAL_PROXY_TOKEN` của deployment riêng. Chạy từ thư mục gốc, đặt `$env:PYTHONPATH = (Resolve-Path routerlab/src).Path`. Khi cần tránh timeout khởi động, dùng lệnh dưới ngay trước batch. Lệnh đánh thức GPU và tính phí, không sinh văn bản. Không dùng làm kiểm tra định kỳ vì sẽ giữ container hoạt động.

```powershell
python -B routerlab/scripts/check_tau2_l4_parallel.py --ready
```

## Kiểm tra tải khi cần

[Công cụ kiểm tra](../scripts/check_tau2_l4_parallel.py) mặc định chỉ in kế hoạch. Thêm `--run --jobs 5` hoặc `--run --jobs 8` để thực sự gửi 8 yêu cầu tổng hợp. Không cần chạy kiểm tra tải trước mỗi batch.

Lần kiểm tra đầu trên L4 mất 252,6 giây để nhận danh sách model khi khởi động nguội. Mỗi nhóm dùng 8 prompt có độ dài khoảng 10–34 nghìn token và đầu ra ngắn. Mỗi prompt có tiền tố riêng để hạn chế tái sử dụng cache giữa các lần chạy. Cả 32 yêu cầu trả đúng tên tool và mã đơn hàng. Thứ tự và thời gian từng nhóm như sau.

| Worker | Giây cho 8 yêu cầu |
|---:|---:|
| 8 | 15,95 |
| 5 | 15,04 |
| 8 | 14,94 |
| 5 | 15,42 |

Đây là phép kiểm tra tải tổng hợp, chưa đo tốc độ episode τ²-Bench. Tính chi phí thực tế theo thời gian container hoạt động, gồm cả khởi động và thời gian nhàn rỗi. Không cộng thời gian từng request đang chạy song song để tính tiền GPU.
