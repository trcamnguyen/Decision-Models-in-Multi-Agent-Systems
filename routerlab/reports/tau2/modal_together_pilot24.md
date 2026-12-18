# τ²-Bench Telecom · Pilot24 với DeepSeek Flash qua Together

> Bản lưu theo giai đoạn. Các đường dẫn trace nội bộ đã lược bỏ. Xem [báo cáo tổng hợp](../../docs/TAU2_DEVELOPMENT_REPORT_VI.md) và [hướng dẫn bản công khai](../../docs/TAU2_REPRODUCTION_VI.md).

Ngày 17/12/2026, Single đạt 24/24, JEV đạt 22/24 và Fixed đạt 14/24. Evaluator native chấm đủ 72 lượt. Cả 1.516 phản hồi của người dùng mô phỏng đều ghi nhận Together là nhà cung cấp. Không có lỗi trong 627 lần người dùng mô phỏng gọi công cụ.

## Kết quả trên cùng 24 task

| Phương pháp | Pilot trước | Pilot Together | Tỷ lệ | Lượt Qwen | Lượt router | Lượt DeepSeek | Lỗi công cụ của caller |
|---|---:|---:|---:|---:|---:|---:|---:|
| Single | 18/24 | 24/24 | 100% | 443 | 0 | 561 | 0/233 |
| Fixed | 9/24 | 14/24 | 58,3% | 349 | 0 | 365 | 0/136 |
| JEV | 19/24 | 22/24 | 91,7% | 455 | 476 | 590 | 0/258 |

Đã đối chiếu từng ID với manifest và từng điểm với reward native. Không có lượt chạm trần 150 bước, dừng vì lỗi, lỗi hạ tầng hoặc vi phạm giao thức của harness. Cả 356 lượt caller vừa nhắn vừa gọi công cụ đều có kết quả công cụ tương ứng.

| So sánh | Chỉ bên trái pass | Chỉ bên phải pass | Cùng pass | Cùng trượt |
|---|---:|---:|---:|---:|
| Single và JEV | 2 | 0 | 22 | 0 |
| Single và Fixed | 10 | 0 | 14 | 0 |
| JEV và Fixed | 9 | 1 | 13 | 1 |

Single đạt điểm tối đa trong pilot nên không còn cơ hội đo mức tăng tỷ lệ pass so với Single trên chính 24 task này. JEV cần thêm 12 lượt Qwen và 476 lượt router so với Single, nhưng dùng ít token Qwen hơn (3.859.202 đầu vào và 36.815 đầu ra, so với 4.132.773 và 38.947). Đây là một trial trên mẫu đã dùng trong quá trình phát triển. Chưa thể suy rộng thứ hạng sang bộ 200 task.

## Kiểm tra các lượt trượt

- **JEV** chọn STOP 21 lần, 20 lần pass. Ba lượt do caller kết thúc có 2 lần pass. Hai task trượt đều chưa thỏa điều kiện gửi MMS. Ở `telecom-036`, JEV chọn STOP ngay sau khi công cụ báo chuyển sang nhân viên thành công. Ở `telecom-037`, caller kết thúc sau khi được báo chuyển sang nhân viên. Single pass cả hai. Fixed pass `telecom-037`.
- **Fixed** thực hiện chuyển sang nhân viên ở 15 task, 5 pass và 10 trượt. Trong 14 task kết thúc bằng tín hiệu `###TRANSFER###`, có 4 pass và 10 trượt. Chuyển thành công không tự động thỏa điều kiện chấm.
- **Single** chuyển sang nhân viên ở 4 task, cả 4 pass.

## Đối chiếu với pilot trước

Thiết lập đã lưu của từng phương pháp chỉ thay đổi ở `user_simulator.extra_body.provider`. Danh sách `only` chỉ gồm `together`, với `allow_fallbacks: false`. Theo [tài liệu OpenRouter](https://openrouter.ai/docs/guides/routing/provider-selection), quy tắc này giới hạn nhà cung cấp được phép xử lý yêu cầu. Đã đối chiếu trường `raw_data.provider` trên từng phản hồi. Không khóa nhà cung cấp của router JEV.

Giữ nguyên Qwen3.5-9B BF16 trên Modal, DeepSeek V4.1 Flash 1214, JEV-1.13, seed 42, 1 trial, tối đa 150 bước, `enforce_communication_protocol: false`, quyền STOP và xử lý `tool_only` cũ phía worker. Không thêm `tool_only` cho caller. Chạy lại toàn bộ, không nhập điểm cũ.

Ở pilot trước, 199/667 lần caller gọi công cụ bị lỗi, 15 lượt chạm giới hạn lỗi. Lần này hai số tương ứng là 0/627 và 0. So với pilot trước, số task đổi từ trượt sang pass và từ pass sang trượt lần lượt là 6 và 0 cho Single, 6 và 1 cho Fixed, 5 và 2 cho JEV. Kết quả cho thấy lựa chọn Together hoạt động tốt trong lần chạy này. Các cuộc hội thoại được sinh lại nên không thể quy mọi thay đổi từng task cho nhà cung cấp.

## Chi phí

Phản hồi OpenRouter ghi nhận 0,034235 USD cho DeepSeek và 0,074494 USD cho JEV, tổng 0,108729 USD. Tính riêng chi phí Modal vì API worker không báo giá theo token. Với [đơn giá Modal](https://modal.com/pricing) cho một L40S, 2 CPU core và 16 GiB RAM, ước tính khoảng 1,2 USD cho khoảng 33 phút gồm khởi động và chờ thu hồi. Đây là dự toán theo thời gian, chưa phải hóa đơn.

So sánh JSON · Single · Fixed · JEV
