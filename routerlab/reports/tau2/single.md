# Global Single · Pilot54 tiếng Anh, 17/12/2026

> Bản lưu theo giai đoạn. Các đường dẫn trace nội bộ đã lược bỏ. Xem [báo cáo tổng hợp](../../docs/TAU2_DEVELOPMENT_REPORT_VI.md) và [hướng dẫn bản công khai](../../docs/TAU2_REPRODUCTION_VI.md).

Qwen3.5-2B chạy trên Modal, tắt thinking, seed 42, temperature 0, top_p 1, tối đa 512 token mỗi lượt. Một trial cho mỗi cấu hình trên cùng 15 Airline, 15 Retail và 24 Telecom. Đã chấm đủ 162 lượt. Mỗi lượt khởi tạo môi trường riêng. Không có JEV hoặc hướng dẫn chọn sẵn miền. Đây là baseline tùy chỉnh.

## Kết quả

| Cấu hình | Airline | Retail | Telecom | Tổng | Tỷ lệ |
|---|---:|---:|---:|---:|---:|
| Hội thoại, dual | 8/15 | 9/15 | 23/24 | 40/54 | 74,07% |
| No-User, required | 1/15 | 0/15 | 0/24 | 1/54 | 1,85% |
| No-User, auto | 0/15 | 2/15 | 20/24 | 22/54 | 40,74% |

Mỗi cấu hình có cùng ba policy và cùng danh mục tool giữa các task. Khi có caller, chỉ Telecom có dual-control theo nghĩa cả hai phía đều điều khiển môi trường. DeepSeek V4.1 Flash 1214 qua Together làm caller. Với No-User, Telecom dùng ticket gốc và bộ tool solo. Hai miền khác dùng ticket tùy chỉnh lấy từ yêu cầu, thông tin và điều kiện khách hàng cung cấp. Ticket gắn vào đầu vào model một lần, không có lượt khách trong 108 trace No-User. Ticket không thể tái hiện hoàn toàn quá trình hỏi lại và thương lượng. Các điều kiện hoặc thông tin vốn chỉ được tiết lộ về sau có thể đã xuất hiện từ đầu.

## Hành vi

| Chỉ số | Hội thoại | Required | Auto |
|---|---:|---:|---:|
| Task có gọi sai miền | 6 | 15 | 13 |
| Lượt gọi sai miền | 33 | 147 | 62 |
| Lượt gọi sai tên hoặc thiếu tiền tố trong miền | 9 | 0 | 32 |
| Lỗi đối số thừa | 1 | 240 | 3 |
| Kết thúc vì quá nhiều lỗi | 2 | 42 | 3 |
| Hết bước | 0 | 7 | 0 |
| Hết cửa sổ ngữ cảnh | 0 | 2 | 0 |
| Agent error | 0 | 0 | 27 |
| Lượt Qwen | 975 | 1.310 | 735 |
| Token Qwen | 19.564.994 | 35.494.834 | 16.367.356 |

- Hội thoại có 33 lần gọi sai miền. Có 32 lần trên 5 task Airline, 1 lần trên 1 task Retail. Trong 14 task trượt chỉ có 3 task từng gọi sai miền. Airline 006 liên tục tra cứu thuê bao cho yêu cầu về chuyến bay. Retail 068 đạt yêu cầu DB nhưng thiếu thông tin tổng tiền. Retail 038 đạt phần nội dung nhưng không đạt DB.
- Trên Telecom, Native Single cũ cùng caller đạt 21/24. Global Single giải thêm 014, 037 và 046 nhưng trượt 043. McNemar chính xác hai phía p = 0,625. Hội thoại và thời điểm cung cấp dịch vụ khác nhau. Không suy ra Global Single tốt hơn từ pilot này.
- Required dùng cách yêu cầu tool của LLMSoloAgent. Trên Telecom, 23 task gặp 230 lỗi đối số thừa. Trong 033, model gửi app_name cho hàm kiểm tra Wi-Fi Calling không có đối số. Một phép thử rút gọn đã tái hiện hành vi này với required và trả đúng đối số rỗng với auto. Chưa xác định riêng tác động của model, template và bộ giải mã.
- Auto được bổ sung sau khi phát hiện vấn đề, chạy lại đủ 54 task riêng biệt. Có 27 lượt kết thúc agent_error vì không hoàn tất theo giao thức solo. Telecom 050 đã có thể gửi MMS, 017 đã chuyển nhân viên thành công nhưng Qwen trả lời bằng văn bản. Cả hai giữ nguyên reward 0. Không trộn điểm tốt nhất giữa hai cấu hình.
- Kết quả No-User chịu tác động mạnh từ giao thức tool, cách kết thúc và quy mô bộ tool. Không dùng chênh lệch này làm ước lượng riêng cho đóng góp của user simulator. So sánh MAS nên ghép theo task, cùng chế độ, cùng quyền và cách gọi tool. Chưa có kết quả MAS trong thí nghiệm này.

## Chi phí và kiểm chứng

| Phí ghi nhận trong trace, USD | Hội thoại | Required | Auto |
|---|---:|---:|---:|
| Caller | 0,027417 | 0 | 0 |
| Chấm nội dung | 0,166209 | 0,003670 | 0,008582 |

Tổng phí OpenRouter trong trace là 0,205877 USD. Chưa gồm Modal. Bộ chấm Communicate dùng GPT-5.5 qua OpenRouter, giới hạn 2.048 token. Bộ chấm NL Assertion dùng GPT-5.4 Mini qua OpenRouter. Giữ lỗi dịch vụ và các lần khởi tạo lỗi riêng trong error-*.json. Ba trace Airline được chấm lại sau lỗi xác thực hoặc giới hạn yêu cầu. Hai ca Retail hết ngữ cảnh được phục hồi từ lịch sử đã lưu, gắn lý do context_window_exceeded và đưa vào evaluator gốc, không gọi lại worker. Một ca hết bộ nhớ khi đánh giá được chấm lại từ trace.

Đối chiếu ID, seed, model, provider, policy, reward, tên và ID lời gọi gốc so với quyết định thực thi. Không ghi nhận việc thực thi lời gọi khác miền. Thời gian runtime_s là thời lượng episode, có chạy đồng thời và không thể cộng thành giờ GPU. Với hai ca hết ngữ cảnh thời gian chỉ tính giữa các tin nhắn quan sát được.

[CSV từng lượt](single_modes.csv) · Tổng hợp và cặp bất đồng · Giao thức gốc · Bản chấm Airline · Ticket · Phục hồi ngữ cảnh · Auto
