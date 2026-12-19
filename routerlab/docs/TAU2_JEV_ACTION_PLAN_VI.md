# Thử cách trình bày phản hồi cho Qwen3.5-2B

## Câu hỏi và giới hạn

Giữ nguyên JEV, caller, Reviewer, policy, tool, quyền STOP và hai lượt sửa. [Lần trước](TAU2_JEV_FEEDBACK_RESULTS_VI.md) đã khắc phục mất feedback, nhưng 52/59 lượt sau hủy vẫn lặp lệnh. Phản hồi trước đây nằm trong system prompt trước toàn bộ lịch sử. Thử chuyển nó tới cuối đầu vào riêng cho lần sửa, kèm chỉ dẫn chọn đúng một hành động và kiểm tra lại bằng chứng. Giữ quyết định ở expert. Không ép thay lệnh và không lấy đáp án của benchmark làm đầu vào.

## Thứ tự kiểm tra

1. [Phát lại](../scripts/probe_tau2_action_feedback.py) lần sửa đầu của mỗi nhóm task × vị trí × đề xuất. Có 18 nhóm Core trên 10 task và 4 nhóm từ lần chạy tiếp theo trên 2 task đã xuất hiện trong Core. Ba nhánh cùng đầu vào gồm cách cũ, nhắc tự cân nhắc ở cuối nhưng không có feedback cụ thể và cách mới có feedback. Đảo thứ tự ba nhánh. Không đưa lời nhắc riêng vào lịch sử simulator. Đếm hành động lặp, tool đọc, văn bản, lệnh ghi khác và lượng token. Chấm riêng thay đổi đúng trọng tâm qua trace.
2. Tiêu chí đọc trace là giải quyết điều kiện đang thiếu bằng hỏi khách đúng nội dung, đọc đúng dữ liệu, từ chối hay chuyển giao đúng quy định, hoặc sửa lệnh theo thông tin đã được cho phép. Không ghi nhận câu nói chung chung, lặp chẩn đoán chưa có căn cứ, yêu cầu khách dùng tool của nhân viên, thao tác mới trái bằng chứng hay văn bản dở dang. Ghi riêng ca mơ hồ. Không coi lời Reviewer là đáp án.
3. Chỉ thử hội thoại thật khi tỷ lệ lặp giảm ít nhất 20 điểm phần trăm trên 18 nhóm Core, có tiến bộ cụ thể trên ít nhất hai miền và không phát hiện thao tác nguy hiểm mới chưa xử lý. Chọn toàn bộ 13 task có ít nhất một review ở Core trước thay đổi. Đóng băng cấu hình trước khi chạy. Đếm cả các task không còn phát sinh review. So sánh ghép cặp với Core và Single đã lưu, báo cáo riêng chi phí API, token và GPU. Không suy rộng kết quả lên toàn bộ Pilot54.
4. Nếu còn điểm nghẽn có bằng chứng, kiểm tra thay đổi tiếp theo trên các trạng thái cụ thể trước khi cân nhắc chi cho hội thoại. Không chạy lặp tìm điểm cao. Chưa thể khẳng định lợi ích riêng của định tuyến khi chưa có đối chứng cùng công cụ và Reviewer.

## Ngân sách trước khi chạy

OpenRouter còn khoảng 5,12 USD. Theo mức 24 USD Modal đã đặt cho dự án, còn khoảng 1,98 USD credit. Core cũ tốn 0,249 USD API cho nhóm 13 task và khoảng 3.938 giây cộng dồn theo episode, có thể chạy song song. Ưu tiên 66 lượt Qwen có đối chứng, sau đó tối đa 13 episode đã chọn mỗi đợt. Kiểm tra lại credit và thời gian còn lại trước khi mở đợt mới. Không đổi cách co GPU sau 300 giây.
