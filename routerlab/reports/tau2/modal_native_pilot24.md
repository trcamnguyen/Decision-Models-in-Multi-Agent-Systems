# τ²-Bench Telecom · Pilot24 với kiểm tra giao tiếp đặt ở mức mặc định

> Bản lưu theo giai đoạn. Các đường dẫn trace nội bộ đã lược bỏ. Xem [báo cáo tổng hợp](../../docs/TAU2_DEVELOPMENT_REPORT_VI.md) và [hướng dẫn bản công khai](../../docs/TAU2_REPRODUCTION_VI.md).

Ngày 17/12/2026, evaluator native chấm đủ 72 lượt trên cùng 24 task, một trial, seed 42. **JEV đạt 19/24, Single 18/24 và Fixed 9/24.** Trong cả 11 task mà JEV và Single khác điểm, bên trượt đều chạm ngưỡng lỗi công cụ của khách hàng mô phỏng. Chưa đủ cơ sở kết luận JEV hiệu quả hơn Single.

## So sánh với pilot trước

| Phương pháp | Pass trước | Pass mới | Tỷ lệ mới | user_error trước → mới | too_many_errors mới | Lượt worker | Lượt router |
|---|---:|---:|---:|---:|---:|---:|---:|
| Single | 6 | 18 | 75,0% | 18 → 0 | 6 | 413 | 0 |
| Fixed | 2 | 9 | 37,5% | 12 → 0 | 4 | 345 | 0 |
| JEV | 3 | 19 | 79,2% | 20 → 0 | 5 | 371 | 389 |

Đã đối chiếu từng điểm với reward native, từng ID với manifest và cấu hình với pilot trước. Không có lỗi hạ tầng, lỗi giao thức trước chấm hoặc lượt chạm trần 150 bước. Giữ nguyên 24 task trong mẫu số của mỗi phương pháp.

- Thay đổi duy nhất trong thiết lập thí nghiệm là `enforce_communication_protocol: false` cho ba cấu hình Modal. Dùng Qwen3.5-9B BF16 trên Modal, DeepSeek V4.1 Flash 1214 và JEV-1.13 qua OpenRouter. Chạy mới toàn bộ. Số tác vụ song song lần lượt là 6, 5 và 5 cho Single, Fixed và JEV.
- Không thêm bộ lọc `tool_only` cho caller. Giữ tùy chỉnh `worker.mixed_response: tool_only` đã có ở phía Qwen của cả ba phương pháp. Bộ điều phối τ²-Bench chuyển phản hồi caller có tool đến môi trường. Cả 361 lượt caller vừa nhắn vừa gọi tool đều có kết quả tool tương ứng, gồm 121 lượt Single, 116 Fixed và 124 JEV. Trong đó 79 lượt nhận lỗi thực thi.
- JEV chọn STOP 18 lần, cả 18 đều pass. Một lượt khác pass khi caller dừng. Fixed chuyển sang nhân viên hỗ trợ 15 lần, trong đó 4 pass và 11 trượt. Single có 4 lượt chuyển nhân viên, cả 4 pass.

## Kết quả ghép cặp

| Phương pháp | Chỉ bên trái pass | Chỉ bên phải pass | Cùng pass | Cùng trượt |
|---|---:|---:|---:|---:|
| JEV và Single | 6 | 5 | 13 | 0 |
| JEV và Fixed | 14 | 4 | 5 | 1 |
| Single và Fixed | 9 | 0 | 9 | 6 |

## Lỗi công cụ phía caller

Trong 667 lần caller gọi công cụ có 199 lần lỗi. Có 193 lần truyền tham số không được hỗ trợ và 6 lần truyền trùng `tool_name`. Cả 15 lượt kết thúc với `too_many_errors` đều có 10 lỗi phía caller. Chỉ 4 task không gặp bất cứ lỗi công cụ nào của caller ở cả ba phương pháp.

| Nhà cung cấp do OpenRouter ghi nhận | Số lần gọi công cụ | Số lỗi |
|---|---:|---:|
| Inferact vLLM | 205 | 199 |
| Together | 312 | 0 |
| Relace | 91 | 0 |
| CoreWeave | 29 | 0 |
| ModelRun | 19 | 0 |
| Sail Research | 11 | 0 |

Nhà cung cấp có thể thay đổi giữa các lượt. Lỗi có liên hệ với nhà cung cấp, nhưng dữ liệu này chưa xác định được nguyên nhân bên trong dịch vụ. Trước khi mở rộng, nên thử cố định một nhà cung cấp cho caller, chẳng hạn Together, rồi chạy cùng 24 task cho cả ba phương pháp. Không loại bỏ hoặc chấm lại riêng các lượt trượt.

## Chi phí

OpenRouter ghi nhận 0,080070 USD cho caller và 0,059307 USD cho JEV, tổng 0,139377 USD, khớp mức thay đổi chi phí trên khóa API. Modal tính theo thời gian sử dụng GPU, CPU và RAM. Trường `native_agent_cost` trống vì endpoint worker không báo giá theo token.

So sánh JSON · Single · Fixed · JEV
