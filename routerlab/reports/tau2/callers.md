# Đổi user simulator trên Telecom Pilot24

> Bản lưu theo giai đoạn. Các đường dẫn trace nội bộ đã lược bỏ. Xem [báo cáo tổng hợp](../../docs/TAU2_DEVELOPMENT_REPORT_VI.md) và [hướng dẫn bản công khai](../../docs/TAU2_REPRODUCTION_VI.md).

Ngày 17/12/2026. Qwen3.5-2B Native Single đạt 21/24 với DeepSeek V4.1 Flash 1214 và 23/24 với GPT-4.1. Chênh lệch 8,33 điểm phần trăm. Cả 48 episode có điểm. Không chạy lại task đã có điểm.

| Chỉ số | DeepSeek qua Together | GPT-4.1 qua OpenAI |
|---|---:|---:|
| Mobile data | 7/8 | 8/8 |
| Service | 6/6 | 5/6 |
| MMS | 8/10 | 10/10 |
| Task không yêu cầu chuyển nhân viên | 17/20 | 20/20 |
| Lượt Qwen | 487 | 579 |
| Trung vị lượt Qwen mỗi task | 18 | 22,5 |
| Token Qwen | 4.700.863 | 5.657.211 |
| Lượt caller | 637 | 749 |
| Lượt caller có cả text và tool call | 165 | 7 |
| Tool error do simulator ghi, assistant / caller | 0 / 0 | 0 / 0 |
| Task Qwen gọi chuyển nhân viên | 8 | 5 |
| Task kết thúc với max_steps | 0 | 1 |
| USD caller theo usage OpenRouter | 0,015717 | 2,591180 |

Chi phí chỉ gồm caller. Bộ DeepSeek đã lưu từ trước. Chi phí máy chủ Modal chưa cộng vào bảng. Cấu hình chạy mới giới hạn provider ở OpenAI, không fallback. OpenRouter trả về model openai/gpt-4.1, không xác nhận được snapshot có ngày của bài báo.

## Bốn task đổi kết quả

| Task | DeepSeek | GPT-4.1 | Quan sát từ trace |
|---|---|---|---|
| 014 | Trượt | Pass | Qwen từng chuyển nhân viên khi còn bước cần làm. Lần mới khách chuyển sang 4G/5G, bật roaming và kiểm tra được 275 Mbps. |
| 025 | Pass | Trượt | Cả hai đều có transfer thành công ở đầu hội thoại. DeepSeek phát tín hiệu kết thúc. GPT-4.1 tiếp tục chờ và Qwen tiếp tục trả lời đến giới hạn 150 bước. Điểm gốc là 0. |
| 037 | Trượt | Pass | Ở lần mới khách báo có storage và phone, Qwen yêu cầu cấp SMS ngay và xác minh lại. Ở lần cũ Qwen chuyển hướng sang APN. |
| 046 | Trượt | Pass | Qwen hướng dẫn cấp cả storage và SMS rồi nạp dung lượng. Sau khi khách xác nhận gửi MMS thành công, Qwen vẫn gọi chuyển nhân viên. Hai điều kiện đánh giá đều đạt. |

20 task cùng pass, 0 cùng trượt, 3 chỉ GPT-4.1 pass và 1 chỉ DeepSeek pass. McNemar chính xác hai phía p = 0,625 trên bốn cặp bất đồng. Chưa đủ bằng chứng để xác định chiều tác động ổn định. Một trial mỗi task, Pilot24 đã dùng để phát triển. Hai dịch vụ có thể khác nhau về cách phục vụ model. Không quy thay đổi cho riêng mức hợp tác của caller. Cả hai lượt đều dùng Native Single nên chưa đo tương tác giữa caller và router.

Đối chiếu theo từng cặp đã khớp mã harness, native runtime, manifest, checkpoint worker, tham số worker, seed, trial, task ID, policy và language context. Hai cấu hình khác tại checkpoint và thiết lập provider của caller. Tắt kiểm tra nghiêm ngặt giao thức ở cả hai lượt. Số lượt chứa text cùng tool không phải số lỗi evaluator.

## Tệp đối chiếu

- Bảng 24 cặp và tổng hợp máy đọc được. ds là DeepSeek, gpt là GPT-4.1.
- Cấu hình GPT-4.1, lượt DeepSeek, điểm gốc và trình chạy riêng.
