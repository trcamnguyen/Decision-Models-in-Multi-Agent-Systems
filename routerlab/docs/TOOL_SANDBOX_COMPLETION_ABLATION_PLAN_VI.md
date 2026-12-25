# Pilot ablation cho trạng thái kết thúc ToolSandbox

Giữ Gemini Decision 1 làm router vì đây là phương pháp giảm end-task pass giữa hai lượt chạy đầy đủ. Dùng cùng Qwen3.5-9B, seed 42, budget 12 lượt executor, 16 tool call mỗi task, tối đa 7 mỗi lượt và bản vá định danh tool call cho cả bốn cấu hình.

| Cấu hình | Thay đổi được kiểm tra |
| --- | --- |
| V1 | Payload, nhãn phản hồi và prompt v1 trên runtime đã vá tool ID |
| V1 + tool | V1 với danh sách tool thực tế theo role trong input của router và executor. Dùng nguyên prompt và logic kết thúc của v1 |
| V2 | Tool map, nhãn phản hồi và prompt của v2 đã chạy trước |
| V3 | Tool map của v2. Tách kết quả của lượt executor khỏi đề xuất kết thúc cả task. Phân biệt điều kiện chặn có thể sửa, dữ liệu cần hỏi người dùng và giới hạn ở cấp hệ thống |

V3 dùng `task_outcome` và tối đa bốn ID sự kiện tool để chỉ nguồn bằng chứng. Router thấy loại kết quả, các ID hiện hữu và loại phản hồi chờ gửi. Nội dung nháp nằm trong harness. Router giữ quyền chọn một role hoặc `STOP` kể cả khi chưa có đáp án. Quyền tool, cách thực thi và giới hạn lượt giống nhau giữa các cấu hình. Cơ chế chống ghi lặp và thay đổi ledger được dành cho thí nghiệm sau.

Chọn trước 12 task từ audit Gemini v1 và v2. Tập gồm năm ca từng tụt điểm, bốn ca từng phục hồi, hai ca pass ở cả hai và một ca fail ở cả hai. Chấm lại cả bốn run theo cùng rubric và đối chiếu số task pass, số lần dừng sớm, giao dịch lỗi hoặc lặp, lượt executor và chi phí. Tập pilot dùng để kiểm tra cơ chế lỗi và hướng cải thiện.
