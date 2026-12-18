# τ²-Bench Telecom · Official 50 · Single và JEV

> Bản lưu theo giai đoạn. Các đường dẫn trace nội bộ đã lược bỏ. Xem [báo cáo tổng hợp](../../docs/TAU2_DEVELOPMENT_REPORT_VI.md) và [hướng dẫn bản công khai](../../docs/TAU2_REPRODUCTION_VI.md).

Ngày 17/12/2026, Single đạt **50/50** và JEV đạt **46/50**. Tập 50 task tiếng Anh của text-v1 gồm 24 task đã chạy với Together và 26 task mới. Cả hai phương pháp dùng Qwen3.5-9B trên Modal, DeepSeek V4.1 Flash 1214 qua Together, seed 42, một trial và tối đa 150 bước. Đây là kết quả RouterLab trên danh sách task chính thức với mô hình caller tùy chỉnh.

| Nhóm | Single | JEV | Cùng pass | Chỉ Single pass | Chỉ JEV pass |
|---|---:|---:|---:|---:|---:|
| Pilot cũ | 24/24 | 22/24 | 22 | 2 | 0 |
| 26 task mới | 26/26 | 24/26 | 24 | 2 | 0 |
| Tổng | 50/50 | 46/50 | 46 | 4 | 0 |

Đã đối chiếu manifest, cấu hình, phiên bản native, mã task và reward của từng lượt. 100/100 lượt có điểm native. Cả 2.283 phản hồi caller đến từ Together, không có lỗi trong 963 lượt gọi công cụ phía caller. Phần 26 task mới chưa được sử dụng trong pilot24.

## Tài nguyên

| Chỉ số | Single mới | JEV mới | Single đủ 50 | JEV đủ 50 |
|---|---:|---:|---:|---:|
| Lượt Qwen | 497 | 440 | 940 | 895 |
| Lượt router | 0 | 464 | 0 | 940 |
| Token Qwen | 4.716.763 | 3.726.278 | 8.888.483 | 7.622.295 |
| Token Qwen + router | 4.716.763 | 5.501.444 | 8.888.483 | 11.208.334 |
| OpenRouter (USD) | 0,015196 | 0,084859 | 0,028172 | 0,172474 |

JEV giảm 14,2% token Qwen trên 50 task, nhưng tổng token Qwen và router tăng 26,1%. Số token của hai loại model không quy đổi trực tiếp thành chi phí. JEV chọn STOP 45 lần, trong đó 42 lần pass.

## Bốn task chỉ Single pass

- `telecom-011` mới. JEV dừng khi khách hàng thấy tín hiệu 5G. Thiết bị chưa bật chuyển vùng dữ liệu và chưa đạt tiêu chí tốc độ. Single hướng dẫn bật chuyển vùng và kiểm tra được 275 Mbps.
- `telecom-048` mới. JEV dừng sau khi chuyển sang nhân viên hỗ trợ. Hai điều kiện về MMS và lượng dữ liệu nạp thêm đều chưa đạt.
- `telecom-036` và `telecom-037` thuộc pilot. Cả hai chưa khôi phục khả năng gửi MMS khi chuyển sang nhân viên hỗ trợ.

## Chi phí của lần chạy mới

OpenRouter ghi nhận trong phản hồi 0,027019 USD cho caller và 0,073036 USD cho router. Tổng 0,100055 USD. Ước tính theo [đơn giá Modal](https://modal.com/pricing) cho một L40S, 2 CPU core và 16 GiB RAM từ 14:33:39 đến 14:53:23, chi phí khoảng 0,73 USD đến khi chạy xong. Nếu GPU chờ thêm đủ 300 giây thì cộng khoảng 0,18 USD, đưa tổng dự kiến cả hai dịch vụ lên khoảng **1,01 USD**. Chưa đối soát hóa đơn Modal. Không cộng toàn bộ phí GPU của pilot trước vào chi phí Single và JEV vì phiên đó dùng chung GPU với Fixed.

So sánh 26 task mới · Kết quả theo từng task trên đủ 50 · Pilot24
