# Kế hoạch Global Dynamic MAS V1 · Pilot54

> Bản lưu theo giai đoạn. Các đường dẫn trace nội bộ đã lược bỏ. Xem [báo cáo tổng hợp](TAU2_DEVELOPMENT_REPORT_VI.md) và [hướng dẫn bản công khai](TAU2_REPRODUCTION_VI.md).

## Câu hỏi và đối chứng

Đánh giá xem một pool chuyên gia dùng chung với JEV có đáng tiếp tục trên τ² hay không. Chỉ dùng Global Single Dual đã chạy một lần làm baseline chính. Khoá protocol, mã runner và adapter, 54 điểm và 54 trajectory bằng SHA-256 trong manifests/tau2_global_single_dual_frozen_s42.json. Kiểm tra lại trước khi chạy và tổng hợp. Không huấn luyện, sửa prompt, chạy lại hoặc chọn lại lượt Single. Không dùng No-User.

Giữ danh sách, thứ tự xáo trộn, seed 42, một trial, tiếng Anh, revision, evaluator native, caller DeepSeek V4.1 Flash 1214 trên Together, Qwen3.5-2B Modal không thinking, temperature 0, top_p 1, 512 token, 150 bước, 10 lỗi, 900 giây và enforce_communication_protocol=False. 15 Airline, 15 Retail, 24 Telecom. Chỉ Telecom có tool riêng của caller. Lần chạy mới có hội thoại riêng. Không phát lại câu trả lời từ Single.

## Thiết kế thử nghiệm

1. Tại mỗi lượt assistant, JEV typesafe/jev-1.13 chọn trực tiếp một trong 12 vai hoặc STOP. Không khóa miền sau lượt đầu. Router đọc yêu cầu ban đầu, lời khách gần nhất, lịch sử công khai rút gọn có nguồn, kết quả tool assistant và vai trước. Không truyền id task, miền thật, bước chuẩn, trạng thái riêng của khách, điểm, lời khuyên chọn vai từ worker hoặc kết quả Single.
2. Worker nhận lịch sử assistant chung, policy đầy đủ của miền do JEV chọn, hướng dẫn chuyên môn và nhóm tool có tiền tố. Mỗi vai được nói chuyện, tra cứu và chuyển người thật theo policy. Phân quyền ghi theo chức năng. Nếu chọn nhầm miền, dispatch gốc vẫn từ chối. Không sửa tên, đối số, nội dung, không tự chọn lại vai sau lỗi. STOP kết thúc ngay, không phát ngôn mới. Điểm do evaluator quyết định.
3. Airline chia tìm chuyến và đặt vé, sửa đặt chỗ, hủy, bồi thường. Retail chia tra cứu và đối soát, chỉnh đơn, trả, đổi. Telecom chia thuê bao, hóa đơn, kết nối, dữ liệu và MMS. Giả thuyết là giới hạn policy và công cụ giảm lẫn miền, còn phân vai giúp theo dõi ràng buộc khi đổi giai đoạn. Chưa thêm lượt phản biện, xác minh độc lập hoặc chống lặp. Chấp nhận rủi ro chọn sai vai và dừng sớm để đo chúng.
4. Kiểm thử offline tập quyền, cách ly dữ liệu, đổi vai, STOP và khóa baseline. Lưu protocol riêng, từng quyết định, chi phí, trajectory trước khi chấm và kết quả riêng theo task. Chạy có giới hạn song song. Giữ điểm 0 và mọi lỗi hành vi. Chỉ tiếp tục phần chưa chấm do hạ tầng. Nếu đã có trajectory, chỉ chấm lại phần thiếu.

## Quyết định sau pilot

Đếm số cặp thắng, thua, cùng đúng, cùng sai, theo miền và tổng. Báo McNemar chính xác hai phía, số lần đổi vai, chọn sai miền, lỗi công cụ, STOP, số lượt và chi phí. Đọc trace các cặp bất đồng để phân biệt hành vi worker, router, caller và cách chấm. Nếu lợi ích ròng dương và có dấu hiệu sửa lỗi lặp lại được, ưu tiên kiểm tra trên dữ liệu mới. Nếu giảm hoặc hòa, chỉ tiếp tục theo hướng sửa cơ chế có bằng chứng, chưa mở rộng. Đây là pilot phát triển, một trial, không thể tách hiệu ứng JEV khỏi chuyên môn hóa, rút gọn policy và tool masking trong phép so sánh này.
