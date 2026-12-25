# Pilot ToolSandbox M4 với chỉ dẫn SR đồng bộ

**Đã hoàn tất 52/52 episode validation. ETP theo cách chấm trước đạt 34/52 (65,38%).** Tăng 12 lượt đạt so với lần ghép schema phẳng và adapter hội thoại nhưng còn prompt cũ. Kết quả bằng pilot v2.1 ban đầu. Chưa chạy test hay M3.

[Thiết kế](../../../docs/TOOLSANDBOX_SR_ALIGNED_VI.md) · [So sánh](comparison.csv) · [52 episode](episodes.csv) · [61 cặp feedback](repairs.csv) · [Nhãn và lý do](assessment.csv) · [Lượt không có bản sửa](unpaired.csv) · [Tin nhắn cần đối soát](delivery_review.csv) · [Lượt simulator](turns.csv)

## Kết quả theo cặp

Bốn router trên cùng 13 ID validation, seed 42. Qwen3.5-9B làm expert, DeepSeek Flash 1214 làm reviewer. Phiên bản mới ts-sr-flat-turn-v2 giữ nguyên schema phẳng, adapter hội thoại, prompt gốc của các vai trò và ngân sách. Chỉ dẫn riêng cho REVISE dùng báo cáo trực tiếp và decoder từ chối dạng bọc cũ. Cột đầu dùng [ETP v2.1 có bằng chứng khôi phục](../pilot/TRANSFER_ETP_VI.md). Cột thứ hai dùng [pilot ghép trước](../combined/README.md). Thắng và thua so với cột thứ hai.

| Router | v2.1 | Phẳng, prompt cũ | Phẳng, prompt mới | Thắng / thua | Native mới | USD thực trả |
|---|---:|---:|---:|---:|---:|---:|
| Jev 1.14 | 8/13 | 6/13 | 7/13 | 2 / 1 | 0,8242 | 0,049924 |
| Nemotron | 9/13 | 7/13 | 8/13 | 1 / 0 | 0,7630 | 0,048520 |
| Gemini Decisions | 8/13 | 4/13 | 10/13 | 6 / 0 | 0,8619 | 0,056762 |
| DeepSeek | 9/13 | 5/13 | 9/13 | 4 / 0 | 0,8279 | 0,041732 |
| **Tổng** | **34/52** | **22/52** | **34/52** | **13 / 1** | **0,8192** | **0,196938** |

Có 21 cặp cùng đạt và 17 cùng trượt so với prompt cũ. So với v2.1 có 8 cặp tăng và 8 cặp giảm. Theo nhóm, thay đổi trạng thái 24/32, tra cứu 4/4, thiếu thông tin 6/16. Mức tăng so với pilot ghép trước lần lượt là 4, 3 và 5 lượt. Không gộp 52 episode thành 52 nhiệm vụ độc lập. Không dùng validation để kết luận router nào tốt nhất hoặc suy ra tác động nhân quả của SR.

## Kiểm tra cơ chế

| Đo lường | v2.1 | Phẳng, prompt cũ | Phẳng, prompt mới |
|---|---:|---:|---:|
| REVISE | 80 | 90 | 67 |
| Đúng schema | 71/76 | 62/62 | 61/61 |
| Tuân thủ đầy đủ | 55/76 | 5/62 | 41/61 |
| Tuân thủ một phần | 18/76 | 3/62 | 10/61 |
| Không tuân thủ | 3/76 | 54/62 | 10/61 |
| Batch tool | 7 | 60 | 3 |
| Báo cáo / câu hỏi | 32 / 32 | 2 / 0 | 24 / 34 |
| Episode hết lượt sửa | 4 | 28 | 6 |

Theo tiêu chí F/P/N của [pilot ban đầu](../pilot/README.md), trợ lý đọc từng cặp nháp và bản sửa theo feedback ở đúng lượt tương ứng. Chưa có người chấm độc lập thứ hai. Có 76 lần review gồm 67 REVISE, 8 ACCEPT và một lần reviewer trả artifact thay verdict ở 12 Nemotron. Sáu REVISE ở giới hạn không còn lượt sinh. Không tính các ca đó vào mẫu số đánh giá tuân thủ.

- **Đổi từ tool sang trả lời.** Cả 42 nháp là lệnh tool sau khi bị bác đều chuyển sang câu hỏi (31) hoặc báo cáo (11). Có 33/42 làm đầy đủ theo reviewer. Ở 33, 35, 36, expert dẫn tool-1 để xác nhận đã xóa thay vì xóa lần hai. Ở 39, 40, expert trả đúng số của Homer từ lần đọc đầu. Trong 57 lượt sửa thuộc vai trò có tool tại đầu dispatch, có 54 câu hỏi hoặc báo cáo. Số tool đầu dispatch không chứng minh quyền gọi ở từng thời điểm sau khi đã tiêu ngân sách.
- **Chiều ngược lại còn yếu.** Chỉ 3/19 bản nháp dạng báo cáo chuyển thành batch. 09.1 và 29.3 sinh lệnh sai hoặc thiếu đối số nên reviewer tiếp tục bác. 11.1 được cho qua nhưng thiếu bộ lọc người gửi. Không có bản sửa dạng batch nào đạt F. 26 và 30 cho thấy trả progress rỗng khi được yêu cầu truy vấn. Không coi tỷ lệ đúng schema là tỷ lệ tuân thủ.
- **Kết quả đầu cuối.** Trong 13 cặp chuyển từ trượt sang đạt, 8 episode có SR (17, 19, 20, 22, 23, 32, 39, 40) và 5 không có SR (10, 16, 25, 31, 38). Ở 32 Gemini, expert xác định Homer từ lịch sử, hỏi số mới, nhận số rồi ghi thành công. Ở 30 Jev, trường hợp duy nhất chuyển từ đạt sang trượt, expert hỏi tên rồi trả progress thay vì tra cứu và hết lượt sửa. 15/28 episode có SR đạt, 19/24 không phát sinh SR đạt. Phân nhóm này phụ thuộc diễn biến trong task.
- **Giới hạn sau giải mã.** Năm báo cáo tuân thủ feedback bị đánh dấu system_blocker_has_no_evidence. Ví dụ 01 Jev nêu thiếu công cụ thời tiết nhưng tên công cụ chưa được công nhận và không có sự kiện hỗ trợ. Hệ tiếp tục hỏi ngày. Ở 11, reviewer yêu cầu vai trò chỉ đọc chuyển việc ghi cho vai trò khác nhưng expert không có quyền điều phối. Chưa nên quy tất cả lỗi cho SLM.

## Độ tin cậy của ETP

Giữ [rubric v1](../../../docs/TOOL_SANDBOX_END_TASK_PASS_RUBRIC_V1_VI.md) và cách trích câu trả lời trước đó. Đã đọc riêng [11 ca cần nhận định](answers.csv). Có 17 stop_incomplete, 12 vẫn đạt vì hậu điều kiện được xác nhận. Hai minefield ở 18 và 21. Trong 84 lượt simulator có 28 lượt kết thúc và 56 phản hồi văn bản. Có 20 lần tiếp tục sau STOP trên 18 episode.

[Ba ca](delivery_review.csv) được bộ trích cũ ghi thiếu câu trả lời cuối dù đã gửi thông điệp. Giữ nguyên nhãn trong bảng để so sánh. 04 DeepSeek chỉ hỏi vị trí. 07 DeepSeek đã gửi đúng giải thích về thiếu công cụ thời tiết, user xác nhận đã hiểu rồi hệ dừng không trọn vẹn. Đây là ứng viên âm tính giả rõ nhất. 24 Jev đã báo không thấy Bart và số tra cứu, sau đó còn một lượt user yêu cầu cập nhật hoặc báo không tìm thấy. Cần xem lại theo cùng một quy tắc cho mọi phương pháp trước khi chốt test. Nếu chỉ công nhận thêm 07 thì 35/52, nếu công nhận cả 07 và 24 thì 36/52. Đó là kiểm tra độ nhạy, không đổi điểm chính hay gán nhãn lại dữ liệu cũ.

## Kiểm tra dữ liệu và chi phí

[Thư mục chạy](../../../runs/litemas_v2_1/ts_aligned_validation_s42) có sổ phí, phản hồi, trace và mã băm. Đã đối soát 1.086 lượt HTTP 200, không còn giao dịch chờ. Chi phí thực 0,19693798392 USD trong trần 0,50 USD, gồm 0,00679107808 USD cho simulator. Có 2.799.191 token gồm 115.096 token simulator. Trung bình 31,09 giây hữu ích/episode theo ledger. Không đưa chi phí pilot vào cột chi phí chuẩn hóa test. Giới hạn quan sát 11 dispatch và 9 tool/episode. Đã tính cả 15 sự kiện từ nhật ký dispatch lỗi. Khóa v1 và v2 lần lượt khớp 59 và 82 tệp. 

Tái lập đối soát offline bằng `python -B scripts/audit_ts_aligned.py` từ routerlab với src và scripts trong PYTHONPATH. [Chương trình](../../../scripts/audit_ts_aligned.py) kiểm tra dữ liệu và ghép nhãn đã đọc. Không sinh lại phản hồi. Đề nghị giữ phiên bản này làm ứng viên, rà soát ngoại lệ chấm hội thoại và lỗi chuyển sang lệnh tool trước khi quyết định test.
