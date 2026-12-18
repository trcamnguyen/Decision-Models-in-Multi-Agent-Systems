# τ²-Bench Telecom · Pilot24 với Qwen trên Modal và DeepSeek Flash

> Bản lưu theo giai đoạn. Các đường dẫn trace nội bộ đã lược bỏ. Xem [báo cáo tổng hợp](../../docs/TAU2_DEVELOPMENT_REPORT_VI.md) và [hướng dẫn bản công khai](../../docs/TAU2_REPRODUCTION_VI.md).

Ngày 17/12/2026, evaluator native đã chấm đủ 72 lượt trên cùng 24 task, 1 trial, seed 42. Có 50 lượt bị chấm 0 do lỗi của người dùng mô phỏng. Chỉ 3 task có đủ cả ba lượt không gặp lỗi này. **Nên kiểm tra lại mô hình mô phỏng trước khi mở rộng lên 200 task.**

## Kết quả

| Phương pháp | Pass | Tỷ lệ | user_error | user_stop | agent_stop | Lượt worker | Lượt router |
|---|---:|---:|---:|---:|---:|---:|---:|
| Single | 6/24 | 25,0% | 18 | 6 | 0 | 243 | 0 |
| Fixed | 2/24 | 8,3% | 12 | 12 | 0 | 196 | 0 |
| JEV | 3/24 | 12,5% | 20 | 0 | 4 | 220 | 224 |

Cả 4 lần JEV chọn STOP đều kết thúc với `agent_stop`, trong đó 3 lần pass. Cả 12 lượt Fixed có `user_stop` đều kết thúc bằng chuyển sang nhân viên hỗ trợ, 2 lượt pass. Không có lượt nào chạm trần 150 bước, lỗi hạ tầng hay lỗi giao thức của harness trước khi chấm.

## Đối chiếu theo task

| So sánh | Chỉ bên trái pass | Chỉ bên phải pass | Cùng pass | Cùng fail |
|---|---:|---:|---:|---:|
| Single và Fixed | 4 | 0 | 2 | 18 |
| Single và JEV | 4 | 1 | 2 | 17 |
| JEV và Fixed | 3 | 2 | 0 | 19 |

Trong 11 task, cả ba phương pháp cùng gặp `user_error`. Có 7 task gặp lỗi ở hai phương pháp, 3 task ở một phương pháp và 3 task không gặp lỗi ở phương pháp nào. Ba task cuối là `telecom-018`, `telecom-021` và `telecom-050`. Giữ nguyên toàn bộ 24 task trong mẫu số. Loại các task theo lỗi phát sinh trong hội thoại có thể làm lệch so sánh.

Đã đối chiếu từng điểm với reward native. Cả 50 lượt `user_error` đều có lời nhắn kèm đúng một lệnh gọi công cụ trong lượt cuối của caller. Orchestrator gốc cấm kết hợp hai hành động này. Lỗi xuất hiện qua nhiều nhà cung cấp trên OpenRouter. Tỷ lệ 50/72 cao hơn mức 19/72 của pilot cũ. Hai lần chạy khác nhau ở worker backend, mô hình caller và trần bước nên chưa thể quy toàn bộ chênh lệch cho một thay đổi cụ thể.

## Thiết lập và chi phí

- Worker dùng Qwen/Qwen3.5-9B BF16, revision `c202236235762e1c871ad0ccb60c8ee5ba337b9a`, vLLM 0.35.0 trên tối đa 1 L40S. Thời gian chờ thu hồi GPU là 300 giây, số container tối thiểu bằng 0.
- Caller dùng `deepseek/deepseek-v4.1-flash-1214` và router dùng `typesafe/jev-1.13` qua OpenRouter. Giữ quyền STOP và không thêm cơ chế chống lặp. Chạy lại từ đầu, không nhập kết quả pilot cũ.
- OpenRouter ghi nhận trong các lượt đã chấm khoảng 0,02893 USD cho caller và 0,02958 USD cho JEV, tổng 0,05851 USD. Chi phí Modal tính riêng theo thời gian sử dụng. Giá trị trống của `native_agent_cost` cho biết API worker không báo giá theo token.
- Chi phí và thời lượng pilot chịu ảnh hưởng của 50 lượt dừng sớm. Không nên nhân tuyến tính để lập ngân sách cho phiên bản đã khắc phục lỗi caller.

Bảng so sánh của harness · Single · Fixed · JEV
