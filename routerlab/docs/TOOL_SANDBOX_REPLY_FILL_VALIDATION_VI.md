# Xác nhận PPLX + bàn giao trên ToolSandbox

Thí nghiệm kiểm tra hai câu hỏi. PPLX + bàn giao có giữ được tỷ lệ hoàn thành của single agent khi chạy đủ 129 mẫu không? Khi executor đã đọc được dữ liệu phù hợp nhưng bỏ trống câu trả lời, một lượt soạn phản hồi bổ sung có cải thiện tỷ lệ hoàn thành so với PPLX + bàn giao không?

## Thiết lập

- **Single agent** dùng Qwen3.5-9B với toàn bộ tool được scenario cấp và có thể dùng ngân sách còn lại trong một dispatch. **PPLX + bàn giao** dùng PPLX Decider v1.3 27B để chọn role hoặc `STOP`, với tối đa 12 dispatch và 7 tool call mỗi dispatch. Các role và user simulator dùng Qwen3.5-9B ở cả hai cấu hình. Hai cấu hình dùng cùng 129 task, seed 42 và giới hạn 16 tool call mỗi task. So sánh phản ánh cả việc phân role, giới hạn tool theo role và bàn giao bằng chứng.
- **Bản vá phản hồi trống** thêm tối đa một lượt gọi cùng executor trong mỗi task để soạn câu trả lời từ hội thoại và các kết quả đọc thành công mà artifact đã trích dẫn. Lượt gọi có tối đa 256 token đầu ra và không có tool. Lượt gọi chỉ có thể bổ sung `message_to_user` vào artifact `task_result` đang trống. Router vẫn chọn thời điểm `STOP`. Tùy chọn `workflow.fill_read_reply` mặc định tắt.
- **Thước đo chính** là End-task Pass (ETP) theo rubric dự án. Điều kiện đạt dựa trên hậu điều kiện thật, câu trả lời thực sự được gửi hoặc phần giải thích đúng blocker, tùy loại task. Similarity là số đối chiếu. Chi phí mô hình lấy từ trace và tính cả user simulator. API tool bên ngoài được theo dõi riêng. [Rubric ETP](TOOL_SANDBOX_END_TASK_PASS_RUBRIC_V1_VI.md)
- **Ngưỡng chọn bản vá** được khóa trước khi chạy. So với PPLX + bàn giao trên cùng 24 task, bản vá cần thêm ít nhất 2 ETP với chi phí tăng tối đa 10%, hoặc giữ hay tăng ETP với chi phí giảm ít nhất 10%. Tập 24 gồm 12 task tra cứu, 8 task thay đổi trạng thái và 4 task thiếu thông tin. Task ID tách khỏi các tập phát triển và các trace phát lại. Một họ ca khoảng cách có mặt ở cả hai tập dưới các task ID khác nhau.

## Phát lại từ trace đã có

Bản vá điền đúng cả ba phản hồi trong nhóm tra cứu có đủ bằng chứng, gồm hai câu trả lời mã cổ phiếu `AAPL` và một câu trả lời khoảng cách `67,96 km`. Cả 12 artifact đã có câu trả lời giữ nguyên. Ba trường hợp khác cũng kích hoạt được lượt điền. Hai trường hợp thuộc nhóm thiết bị, còn một trường hợp tìm đúng tên liên hệ ở lượt đầu của scenario xóa liên hệ nhiều lượt. Phản hồi ở lượt đầu chưa đủ để xác nhận thao tác xóa đã hoàn tất. Sáu lượt gọi soạn thêm có tổng chi phí mô hình ghi trong trace là $0,000214. Phát lại chỉ đánh giá câu trả lời được soạn từ checkpoint đã lưu. ETP được đánh giá riêng từ các lượt giải task mới.

Bộ kiểm thử ToolSandbox đạt 64/64. Các kiểm thử mới xác nhận rằng phản hồi có bằng chứng có thể được bổ sung, phản hồi rỗng từ lượt bổ sung giữ nguyên artifact, và kết quả tool rỗng không kích hoạt lượt gọi thêm.

## Tập xác nhận 24 mẫu

Nhánh bổ sung phản hồi **không được kích hoạt trong cả 24 episode của cấu hình bật bản vá**. Cấu hình này hoàn thành 8/24 task. Các khác biệt giữa hai lần chạy độc lập cần được đọc như biến động của quỹ đạo thực thi. Hai ví dụ trong tập xác nhận là tìm tin nhắn mới nhất bằng mốc bắt đầu bằng đúng thời điểm hiện tại và tìm lời nhắc của ngày hôm qua với cận dưới bằng cận trên. Trong cả hai ca, executor đã nhận được kết quả rỗng từ một truy vấn sai phạm vi. Một lượt soạn câu trả lời dựa trên kết quả đọc thành công sẽ thiếu dữ liệu để khôi phục đáp án.

| Cấu hình | Thay đổi trạng thái | Tra cứu | Thiếu thông tin | ETP | Similarity | Chi phí mô hình (USD) |
|---|---:|---:|---:|---:|---:|---:|
| Single agent | 2/8 | 9/12 | 1/4 | 12/24 | 0,726 | 0,10155 |
| PPLX + bàn giao | 2/8 | 6/12 | 0/4 | 8/24 | 0,716 | 0,03785 |
| PPLX + bàn giao + bản vá | 3/8 | 5/12 | 0/4 | 8/24 | 0,794 | 0,04153 |

Bản vá đạt cùng ETP và tốn thêm 9,7% so với PPLX + bàn giao. Hai cấu hình khác nhau ở đúng hai task theo ETP. Cấu hình bật bản vá làm đúng ca sửa lời nhắc mới nhất và làm sai mốc thời gian của lời nhắc sắp tới. Cả hai ca đều diễn ra khi nhánh bổ sung phản hồi không kích hoạt. Cấu hình bật bản vá được giữ ở tập xác nhận vì không đạt ngưỡng mở rộng.

## Kết quả trên 129 task

| Cấu hình | ETP | Similarity | Milestone similarity | Tool call TB | Giây/task TB | Chi phí mô hình (USD) |
|---|---:|---:|---:|---:|---:|---:|
| Single agent | 65/129 (50,4%) | 0,641 | 0,804 | 10,85 | 24,30 | 0,41421 |
| PPLX + bàn giao | 57/129 (44,2%) | 0,672 | 0,796 | 3,97 | 15,78 | 0,16852 |

| Nhóm | Single agent ETP | PPLX + bàn giao ETP | Task chỉ PPLX đạt | Task chỉ single agent đạt | Single agent USD | PPLX + bàn giao USD |
|---|---:|---:|---:|---:|---:|---:|
| Thay đổi trạng thái | 27/51 | 29/51 | 8 | 6 | 0,11281 | 0,06474 |
| Tra cứu | 34/50 | 26/50 | 2 | 10 | 0,14782 | 0,07729 |
| Thiếu thông tin | 4/28 | 2/28 | 1 | 3 | 0,15358 | 0,02649 |

PPLX + bàn giao giảm **59,3% chi phí mô hình** và **35,1% thời gian trung bình**, với ETP giảm **8/129 task** hay **6,2 điểm phần trăm**. Nhóm thay đổi trạng thái tăng ròng 2 task. Nhóm tra cứu mất ròng 8 task và có 14 lượt thiếu câu trả lời cuối ở PPLX, so với 3 ở single agent. Nhóm thiếu thông tin có ETP thấp ở cả hai cấu hình. PPLX v1.3 chạy qua endpoint `:free` và trace ghi 0 USD cho router. Chi phí tiết kiệm chủ yếu đến từ phần gọi executor và user simulator.

Similarity chính thức tăng từ 0,641 lên 0,672 trong khi milestone similarity giảm từ 0,804 xuống 0,796. PPLX có 16 task chạm minefield, so với 21 ở single agent. Similarity ghi nhận các mức hoàn thành từng phần và phạt minefield. Chênh lệch ETP phản ánh số yêu cầu thực sự được hoàn thành theo rubric nghiên cứu.

Quét lại toàn bộ trace PPLX + bàn giao bằng đúng điều kiện kích hoạt đã khóa cho kết quả **0/129 task đủ điều kiện bổ sung phản hồi**. Có 103 artifact `task_result` đã có câu trả lời và một artifact `task_result` trống. Artifact trống do role giao dịch sinh ra sau khi lưu lời nhắc đúng, nên ETP của task đó vẫn đạt. Việc thiếu câu trả lời ở các ca tra cứu khác xuất hiện trước khi có một artifact kết quả đọc đủ điều kiện. Điều này giải thích vì sao bản vá giải được các checkpoint đã chọn nhưng có độ bao phủ bằng 0 đối với cấu hình PPLX trong đợt này.

Hai lượt đổi tiền và hai lượt tra cứu bản đồ của single agent có lỗi tạm thời ở một tool call nhưng vẫn có đủ bằng chứng để đạt ETP. Một mẫu thiếu thông tin gặp timeout geocoder. Blocker của mẫu đó là thiếu tool tra thời tiết ở cấp hệ thống, nên timeout geocoder không quyết định nhãn ETP. Hai run đủ 129 task và không có episode kết thúc do lỗi executor hay hết thời gian. Số liệu là kết quả mô tả của một lần chạy cho mỗi cấu hình trên cùng danh sách task. Các lượt gọi API và hội thoại mô phỏng có thể thay đổi giữa các lần chạy.

[Audit 129 mẫu](../runs/freeze-ts-reply-fill-20261215/analysis/full_audit.csv) · [Audit 24 mẫu](../runs/freeze-ts-reply-fill-20261215/analysis/validation_audit.csv) · [Kết quả phát lại](../runs/freeze-ts-reply-fill-20261215/analysis/diagnostic_results.json) · [Kiểm tra độ bao phủ](../runs/freeze-ts-reply-fill-20261215/analysis/reply_coverage.json)
