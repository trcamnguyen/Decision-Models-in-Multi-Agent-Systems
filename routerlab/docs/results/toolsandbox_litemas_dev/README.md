# Jev-LiteMAS trên dev: screen và review

8 task dev (`manifests/toolsandbox_litemas_dev8_s42.json`), chạy ngày 18 và 19/12/2026. **Bản chính là dev-f**: review sau lượt expert, khi tool đã chạy. dev-h (mục cuối) là biến thể duyệt lệnh ghi trước khi chạy, code ở nhánh `codex/toolsandbox-jev-litemas-preexec`. Mẫu nhỏ, mỗi vòng dùng một bản đầu vào hoặc rubric khác nhau, nên chỉ dùng để dò lỗi, không để so sánh router.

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

- dev-e và dev-f có quy tắc chung về lời gọi đã chạy và mô tả role của mọi expert. dev-e còn lẫn mô tả của STOP trong danh sách role; dev-f là bản chính hiện tại.
- Chênh lệch similarity giữa dev-d và dev-f chủ yếu đến từ một task (`modify_contact_with_message_recency_insufficient_information`: 0,0 và 1,0).
- "Tool đã chạy" không tính lời gọi bị harness từ chối, kết quả lấy từ cache và đề xuất bị chặn. Phần lớn là tool đọc.

Tính lại: `python scripts/toolsandbox_litemas/review_stats.py "runs/toolsandbox/litemas*/dev-*"` (cần `PYTHONPATH=src`).

## Lời gọi đã chạy thì sửa không kịp (mục 10.3, bước 5)

`executed_call_cases.jsonl` giữ nguyên bốn trace. Hai trace đầu cùng một task, đều chạm minefield và được 0 điểm:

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

## Thay decision model (dev-g, 18/12/2026)

Cùng 8 task, rubric đóng băng, reviewer, expert pool và B = 12 như dev-f. "Cả hai" thay router và screener; "chỉ router" giữ screener Jev 1.14. Cấu hình model lấy từ `configs/toolsandbox/official_router_profiles.yaml`. Mỗi bản chạy một lần.

| Bản | Similarity | Bỏ task thiếu thông tin (7 task) | Escalate / screen | Accept / revise | USD | Giây/task | Không gửi phản hồi cuối |
|---|---|---|---|---|---|---|---|
| Jev 1.14 (dev-f) | 0,851 | 0,83 | 12/24 | 7/5 | 0,050 | 58 | 1 |
| Gemini Decision 1, cả hai | 0,726 | 0,83 | 3/16 | 1/2 | 0,038 | 36 | 0 |
| Gemini Decision 1, chỉ router | 0,716 | 0,82 | 16/22 | 7/9 | 0,058 | 69 | 1 |
| Nemotron 3.5 Decision 8B, cả hai | 0,742 | 0,85 | 4/22 | 4/0 | 0,029 | 33 | 1 |
| Nemotron 3.5 Decision 8B, chỉ router | 0,824 | 0,80 | 14/19 | 13/1 | 0,042 | 51 | 2 |

- Cả 32 lượt chạy xong, không có quyết định không hợp lệ, đúng model trả lời ở từng vai trò.
- Ba lượt 0 điểm đều ở task thiếu thông tin, do expert đầu tiên gọi `modify_contact` với `person_id="unknown"` ngay trong lượt, trước khi được screen.
- **Vòng sửa gây tác dụng phụ** (`gemini_router`, task gửi tin nhắn): tin nhắn đã gửi đúng ở lượt đầu, nhưng reviewer liên tục đòi sửa vì lời gọi `complete` bị từ chối, dù rubric nói đó không tự động là vi phạm. Ở một lượt sửa, expert gửi thêm một tin nhắn sai nội dung; task hết ngân sách và được 0,50.

## Biến thể: duyệt lệnh ghi trước khi chạy (dev-h, 19/12/2026)

Không phải bản chính. Code ở commit `fd43cc6`, nhánh `codex/toolsandbox-jev-litemas-preexec`.

Cùng 8 task, rubric, expert pool và B = 12 như dev-f. Đổi ba điểm: giữ lệnh ghi để duyệt trước khi chạy, sửa tối đa 2 lần với phản hồi kiểu `prerequisite` của tau2-bench, reviewer là `deepseek/deepseek-v4.1-flash-1214`.

| Bản | Similarity | Escalate / screen | Accept / revise | Lệnh ghi: duyệt / rút | USD | Hết ngân sách |
|---|---|---|---|---|---|---|
| dev-f (bản chính) | 0,851 | 12/24 | 7/5 | – | 0,050 | 1 |
| dev-h | 0,925 | 0/7 | 0/0 | 7/0 | 0,022 | 0 |

- Cả 7 lệnh ghi đều đúng và được Jev cho qua. Mọi lệnh ghi đã chạy đều có lượt duyệt trước đó.
- Vì không có escalate nào, vòng review và sửa không góp phần vào điểm dev-h. Chênh lệch với dev-f là của một lần chạy trên 8 task, không chứng minh biến thể này tốt hơn.
- Task ngày lễ giảm từ 0,787 xuống 0,587 dù gọi tool và tính số ngày đúng ở cả hai bản; hai câu trả lời chỉ khác con số theo ngày chạy.

**Ép chạy nhánh review** (ngoài điểm trên, 7 lượt, expert thật, screener luôn escalate):

| Reviewer | Lệnh đề xuất | Kết quả |
|---|---|---|
| Thật (4 task) | 6 | Chấp nhận cả 6, similarity 0,93–1,00 |
| Luôn từ chối (3 task) | 16 | Không lệnh nào chạy. Lệnh bị rút sau 2 lần sửa, phản hồi được đưa lại khi router chọn lại cùng expert, task kết thúc đúng ở B = 12 |

Khi bị từ chối liên tục, expert đề xuất lại y nguyên 9/16 lần. Phản hồi giả ("người dùng chưa xác nhận") không sát với task, nên tỉ lệ này không nói lên chất lượng sửa thật. Chưa có lượt nào mà reviewer thật từ chối rồi expert sửa thành công trong một task trọn vẹn.

**Hỏi lại trên 15 lệnh ghi khác nhau trong log cũ**, mỗi lệnh 2 lần, hai lần luôn giống nhau:

| | 4 lệnh sai | 11 lệnh còn lại |
|---|---|---|
| Jev 1.14 escalate | 4 | 2 |
| DeepSeek V4.1 Flash 1214 revise (hỏi cả khi Jev cho qua) | 4 | 2 |

Nhãn "sai" do người phát triển gán khi đọc trace; các lệnh lấy từ 8 task nên không độc lập.
