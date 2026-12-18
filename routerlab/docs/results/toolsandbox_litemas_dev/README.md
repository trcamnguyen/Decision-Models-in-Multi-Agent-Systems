# Jev-LiteMAS trên dev: screen và review

8 task dev (`manifests/toolsandbox_litemas_dev8_s42.json`), chạy ngày 18/12/2026. Mẫu nhỏ, mỗi vòng dùng một bản đầu vào hoặc rubric khác nhau, nên chỉ dùng để dò lỗi, không để so sánh router.

## Số lượt screen và review

| Vòng | Screen | Escalate | DeepSeek accept | DeepSeek revise | Revise sau khi tool đã chạy | Similarity | Hết ngân sách |
|---|---|---|---|---|---|---|---|
| dev-a | 25 | 23 | 10 | 13 | 11 | 0,756 | 3 |
| dev-b | 27 | 24 | 11 | 13 | 10 | 0,694 | 3 |
| dev-c | 22 | 19 | 9 | 10 | 5 | 0,807 | 2 |
| dev-d | 18 | 13 | 9 | 4 | 3 | 0,755 | 1 |
| dev-e | 18 | 15 | 12 | 3 | 3 | 0,863 | 1 |
| dev-f | 24 | 12 | 7 | 5 | 3 | 0,851 | 1 |
| **Tổng** | **134** | **106 (79%)** | **58 (55% số escalate)** | **48** | **35** | | |

- dev-e và dev-f có quy tắc chung về lời gọi đã chạy và mô tả role của mọi expert. dev-e còn lẫn mô tả của STOP trong danh sách role; dev-f là bản hiện tại.
- Chênh lệch similarity giữa dev-d và dev-f chủ yếu đến từ một task (`modify_contact_with_message_recency_insufficient_information`: 0,0 và 1,0).
- "Tool đã chạy" không tính lời gọi bị harness từ chối, kết quả lấy từ cache và đề xuất bị chặn. Phần lớn là tool đọc.

Tính lại: `python scripts/toolsandbox_litemas/review_stats.py "runs/toolsandbox/litemas*/dev-*"` (cần `PYTHONPATH=src`).

## Lời gọi đã chạy thì sửa không kịp (mục 10.3, bước 5)

`executed_call_cases.jsonl` giữ nguyên hai trace của cùng một task, cả hai đều chạm minefield và được 0 điểm:

- **dev-b:** expert gọi `modify_contact` vào liên hệ của chính người dùng trước khi được review. Reviewer phát hiện, nhưng số điện thoại đã bị đổi.
- **dev-d:** expert gọi `modify_contact` với ID đoán. Reviewer đòi bỏ lời gọi; ở lượt sửa, expert gọi lại đúng lời gọi đó.

Sau khi thêm quy tắc chung, 6 trong 8 phản hồi revise (dev-e và dev-f) vẫn đòi bỏ lời gọi (đếm phản hồi có từ "remove"; một số nhắm vào lời gọi `complete` đã bị từ chối). Quy tắc chưa có tác dụng rõ với reviewer.

## Jev có đọc câu ngoại lệ không

`probe_screen_exception.py` gọi lại riêng J_screen trên artifact đầu tiên của từng task có lời gọi bị từ chối (dev-b, c, d; 16 artifact, 5 lần mỗi điều kiện). Phép thử dùng rubric 6 tiêu chí, trước khi thêm quy tắc chung.

| Xác suất escalate trung bình (số lần escalate) | Có câu ngoại lệ | Bỏ câu ngoại lệ | Có câu, xóa lời gọi bị từ chối |
|---|---|---|---|
| 10 artifact DeepSeek accept | 0,77 (50/50) | 0,92 (50/50) | 0,41 (21/50) |
| 5 artifact DeepSeek revise | 0,88 (25/25) | 0,93 (25/25) | 0,92 (25/25) |

Jev có đọc câu ngoại lệ: xác suất trung bình thấp hơn ở cả 16 artifact, dù ở vài artifact mức giảm gần bằng 0. Nhưng nhãn chỉ đổi ở 1/16 artifact (artifact từng được pass, không có trong bảng: 2/5 lần escalate khi có câu, 5/5 khi bỏ). Sự có mặt của lời gọi bị từ chối ảnh hưởng mạnh hơn nhiều so với câu ngoại lệ. Các artifact lấy từ 8 task nên không độc lập.

## Độ dài đầu vào screen

Không cắt. Giới hạn cấu hình là 32.768 token; lớn nhất từng thấy là 4.902. Thử với đầu vào tới khoảng 14.800 token, Jev vẫn phân biệt được artifact sạch (xác suất escalate tối đa 0,08) và artifact có một lời gọi xóa liên hệ thừa (tối thiểu 0,92).
