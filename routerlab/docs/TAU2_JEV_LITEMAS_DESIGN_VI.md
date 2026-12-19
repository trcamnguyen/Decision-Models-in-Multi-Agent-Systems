# Jev-LiteMAS Core trên τ²-Bench Global Dual

> Tài liệu theo giai đoạn. Xem [kiến trúc chung Jev-LiteMAS](TAU2_DECISION_MODELS_VI.md) và [kết quả Global200](TAU2_GLOBAL200_RESULTS_VI.md) để biết quyết định hiện tại.

> Bản lưu theo giai đoạn. Các đường dẫn trace nội bộ đã lược bỏ. Xem [báo cáo tổng hợp](TAU2_DEVELOPMENT_REPORT_VI.md) và [hướng dẫn bản công khai](TAU2_REPRODUCTION_VI.md).

## Mục tiêu và phạm vi

Đo trên 54 ID đã khóa của Global Single Dual, lần lượt 15 Airline, 15 Retail, 24 Telecom. Một trial, seed 42. Single đã chạy và không được tối ưu lại. Đây là pilot phát triển. Không chọn lại task theo kết quả. So sánh bổ sung với V3.1 và V3.2 mang tính mô tả vì router và hợp đồng quyết định cùng thay đổi.

Dựa trên [Jev-LiteMAS §4, §5.4, phụ lục D](https://arxiv.org/html/2610.21411v1). Áp dụng cho tương tác trực tuyến là điều chỉnh riêng. Paper chưa xác nhận hiệu năng của tổ hợp SLM và LLM này trên τ²-Bench.

## Luồng điều phối

- Dùng typesafe/jev-1.13 cho hai quyết định tách biệt. Ở mỗi lượt công khai, router chọn một trong ba Executor hoặc STOP. Không giữ miền tự động. STOP kết thúc ngay. Caller có thể tự dừng theo giao thức native.
- Ba expert chạy Qwen3.5-2B trên Modal, cùng cấu hình Single. Mỗi expert có toàn bộ policy và tool phía dịch vụ của miền nó phụ trách. Lịch sử công khai, hành động đã thực thi, kết quả tool, phản hồi sửa gần nhất và ngân sách còn lại đi vào quyết định tiếp theo. Không đưa miền thật, dữ liệu riêng của caller, ID bài hay nhãn vào quyết định. Không dùng chuyên gia bổ sung trong Core.
- Các lời nói, thao tác đọc và chuyển người thật đi trực tiếp. Nếu có một trong 19 công cụ ghi của V3.2, giữ nguyên cả nhóm tool call làm bản nháp. JEV xem bằng chứng công khai, policy của vai đã chọn, tên tool cùng tham số. PASS cho thực thi. ESCALATE gọi một Reviewer độc lập.
- Reviewer dùng DeepSeek V4.1 Flash 1214 qua Together, cùng model với caller nhưng ngữ cảnh độc lập, không có tool. LLM đánh giá lại từ dữ liệu công khai và quy tắc, có quyền ACCEPT hoặc REVISE kèm chỉ dẫn có căn cứ. Không đưa ra quyết định định tuyến hoặc tự sửa dữ liệu.
- Khi REVISE, trả bản nháp và feedback cho chính expert tạo bản nháp. Expert có thể tra cứu, hỏi lại, trả lời hoặc tạo bản nháp mới. Kiểm tra lại mọi bản ghi mới. Đây là giao thức sửa cục bộ theo Algorithm 1. Quyền STOP không bị thay bằng kiểm tra hoàn thành tự động. Artifact được duyệt chưa có nghĩa task hoàn tất.
- Giới hạn hai lần sửa liên tiếp cho một lượt, sau đó hủy bản nháp chưa duyệt và trả quyền cho router cùng bằng chứng. Mỗi đề xuất ghi chưa gửi và mỗi lượt review tiêu thụ bước riêng. Quyết định screening gắn với bản nháp. Không gửi bản nháp bị bác, feedback hay tin nhắn giả cho caller hoặc evaluator. Tôn trọng 150 bước, 10 lỗi và 900 giây mỗi episode.
- Cùng simulator, Together, evaluator native, seed, manifest, enforcement và worker với baseline. Reviewer chỉ làm việc trước ghi, tách biệt với LLM chấm điểm native. Chỉ retry lỗi hạ tầng chưa chấm. Không chạy lại điểm thấp.

## Tiêu chí quyết định trước khi chạy

1. Báo cáo trước hết tỷ lệ đạt native, các cặp thắng/thua, McNemar chính xác hai phía, phân bố theo miền. Không suy diễn từ một trial hay thay đổi tiêu chí sau khi xem điểm.
2. Đo số lỗi tool phía agent, số ca gặp lỗi, sai miền, số lượt và token Qwen, token điều phối và review, USD từng thành phần. So sánh tổng chi phí phải tính cả GPU. Báo cáo chi phí không đo được.
3. Theo dõi số PASS, ESCALATE, ACCEPT, REVISE, đề xuất thay đổi, chuyển sang đọc hoặc hỏi lại. Xem bằng chứng trước thao tác, chỉ rõ sửa đúng, sửa hại hoặc chưa đủ cơ sở. Không xem thay đổi bản nháp hoặc giảm token Qwen là bằng chứng tăng accuracy.
4. Kiểm tra tiền lệ của cải thiện ở V3.1. Lợi ích từ thu hẹp công cụ, review và thay đổi hội thoại có thể trộn lẫn. Không quy hiệu ứng nhân quả cho JEV hay Reviewer nếu chưa có đối chứng cùng cấu hình tắt review.
