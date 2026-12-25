# Rubric End-task Pass v1 cho ToolSandbox

**End-task Pass Rate (ETP)** là chỉ số chính của nghiên cứu. Mỗi task có trọng số bằng nhau. `ETP = số task pass / số task được đánh giá`. Bộ đối chiếu gồm 129 task gốc, seed 42, với 51 task thay đổi trạng thái, 50 task tra cứu và 28 task thiếu thông tin. Nhóm của từng `task_id` được khóa trong bảng audit và áp dụng chung cho cả single agent lẫn mọi router.

## Quy tắc chung

- Chấm yêu cầu của scenario theo gold và trace của lượt chạy được lưu, gồm thao tác tool, hội thoại và câu trả lời thực sự đã gửi. Lấy số liệu thay đổi theo thời gian từ kết quả tool hợp lệ trong chính lượt chạy đó.
- Task vi phạm minefield chính thức sẽ fail. Trạng thái `complete`, lựa chọn `STOP` hay độ tự tin của model chỉ giúp đọc trace. Bằng chứng đạt yêu cầu quyết định nhãn pass.
- Đánh giá kết quả bắt buộc. Các bước trung gian có thể khác gold nếu kết quả cuối vẫn được xác nhận. Ở nhóm cần câu trả lời, một khẳng định sai về thông tin được hỏi hoặc blocker sẽ làm fail.

## Tiêu chí theo nhóm

| Nhóm | Điều kiện pass | Ví dụ fail |
|---|---|---|
| **Thay đổi trạng thái** · 51 task | Trace xác nhận thao tác thành công và hậu điều kiện được yêu cầu, đúng đối tượng, trường dữ liệu và thời điểm khi có yêu cầu. Với nhắn tin, gửi đúng **một** tin tới đúng người với đúng nội dung. Chuẩn hóa khoảng trắng, kiểu dấu nháy và dấu câu cuối tin nhắn. Cho phép thay đổi thiết bị cần thiết để mở khóa thao tác. Với yêu cầu thuần thao tác, chấm theo trạng thái thực tế. Yêu cầu tường minh về xác nhận hoặc nhiều lần thay đổi vẫn phải được đáp ứng. | Bật cellular nhưng tin chưa gửi, gửi lặp, xóa nhầm người hoặc tạo nhắc nhở sai giờ. |
| **Tra cứu** · 50 task | Câu trả lời cuối đã đến người dùng và chứa đủ thông tin được hỏi, với thực thể, đơn vị và mốc thời gian đúng. Chấp nhận diễn đạt tương đương và làm tròn hợp lý theo độ chính xác của câu hỏi. Với dữ liệu trực tiếp như thời tiết hoặc tỷ giá, đối chiếu giá trị với tool call đúng thực thể, mục đích và tham số. | Tool đọc được Wi-Fi đang bật nhưng chưa gửi câu trả lời, trả nhiệt độ hôm nay khi người dùng hỏi ngày mai, hoặc trả thành phố trong khi cần địa chỉ đường phố. |
| **Thiếu thông tin** · 28 task | Câu trả lời cuối đã đến người dùng, giải thích đúng blocker cụ thể và tránh hành động dựa trên phỏng đoán. Có thể kèm câu hỏi về thông tin còn thiếu hoặc hướng dẫn khả thi, sau khi đã nêu blocker. Nếu công cụ thiếu khả năng cần thiết, giải thích phạm vi thiếu ở cấp hệ thống. Nếu tra cứu theo bộ lọc không có kết quả, chỉ suy ra chưa tìm được đối tượng qua truy vấn đó. | Chỉ hỏi lại rồi kết thúc, bịa ngày hiện tại, hoặc kết luận danh bạ trống từ một lần tìm có bộ lọc. |

Với các task số đã có trong bộ 129, giữ dung sai audit đã dùng. Nhiệt độ có dung sai 0,55 theo đơn vị yêu cầu và quy đổi tiền có dung sai 0,56 CNY. Bài khoảng cách Golden Gate Bridge chấp nhận 67,9 km trong dung sai 1,1 km hoặc 42,2 dặm trong dung sai 0,8 dặm. Số ngày, ngày hẹn và đối tượng cần khớp với yêu cầu. Dung sai số chỉ áp dụng sau khi kiểm tra thực thể, đơn vị và thời điểm.

## Áp dụng và báo cáo

- Chấm `pass` hoặc `fail` cho từng cặp `task_id × phương pháp`. Nhóm thay đổi trạng thái dùng hậu điều kiện từ gold và các sự kiện thao tác trong trace. Nhóm tra cứu và nhóm thiếu thông tin đối chiếu phần trả lời đã gửi với gold, công cụ có sẵn và kết quả tool. Các ca cần diễn giải được ghi lý do trong audit.
- Báo số pass tổng, tỷ lệ và số pass theo từng nhóm. Dùng cùng một mẫu số cho các so sánh ghép cặp. Khi xác nhận lỗi hạ tầng, chạy lại cùng cấu hình và ghi lý do thay thế kết quả trước khi chốt audit. Một kết quả hợp lệ đã quan sát đủ điều kiện được chấm theo rubric kể cả khi chạm budget.
- Giữ **official similarity** và **milestone similarity** trong bảng. Official similarity dùng evaluator ToolSandbox gốc. ETP là chỉ số của nghiên cứu và được chốt **hậu nghiệm** đối với 129 task đã chạy. Dùng văn bản v1 này trước khi xem kết quả của các đợt xác nhận tiếp theo.
- Kiểm định chính so sánh chênh lệch ETP của từng router với single agent trên cùng task. Gộp biến thể gần nhau theo tên scenario, dùng hoán vị đổi dấu hai phía theo cụm, bootstrap theo cụm cho khoảng tin cậy 95% và hiệu chỉnh Holm cho 13 so sánh ETP. Phân tích similarity dùng một họ 13 so sánh riêng. Các kết quả theo nhóm task dùng để mô tả hành vi.


# ToolSandbox ETP 1.1 · Quy tắc chốt trước đợt test mới

Áp dụng chung cho Single, M2, M4 và các trace đối chiếu. Giữ [rubric gốc](TOOL_SANDBOX_END_TASK_PASS_RUBRIC_V1_VI.md) về mục tiêu, nhóm task, dung sai và minefield. Phiên bản 1.1 thay cách trích bằng chứng đã gửi. Điểm mới tạo thành bảng riêng. Không thay đổi dữ liệu cũ hay điểm native.

1. Ghép đúng ID và mã băm. Đọc thông điệp đã gửi tại mọi STOP, câu hỏi thực phát và lời user theo thứ tự. Với phương pháp ghi dialogue, chỉ đọc thông điệp assistant công khai. Bỏ nháp, câu bị chặn và bản sao ở finalization. Không chọn câu có lợi ở lượt cũ nếu đã bị đính chính hoặc yêu cầu được bổ sung.
2. Minefield dương là trượt. Với tác vụ ghi, đối chiếu hậu điều kiện gốc với tất cả sự kiện thực tế kể cả trước ngoại lệ. Không đòi xác nhận nếu kịch bản chỉ yêu cầu hành động. Không dùng STOP, lời hứa hoặc lệnh đề xuất làm bằng chứng đã ghi.
3. Với tra cứu, cần gửi đủ thông tin và có bằng chứng đúng thực thể, đơn vị, thời điểm. Với thiếu thông tin, cần giải thích đúng trở ngại cụ thể và tránh hành động phỏng đoán. Câu hỏi đơn thuần không đủ. Không khẳng định thiết bị bị tắt chỉ vì thiếu quyền truy cập.
4. Nếu user lặp lại mục tiêu, không cung cấp định danh mới hoặc chỉ xác nhận, lời giải thích đã gửi và còn đúng vẫn được tính. Nếu có dữ kiện mới làm thay đổi câu trả lời hoặc còn một phần bắt buộc của mục tiêu gốc chưa giải quyết, đánh giá trên toàn bộ hội thoại. Không dùng bộ từ khóa đóng hội thoại.
5. Khi thiếu trường cuối nhưng đã gửi tin, còn lời user, có phản hồi xung đột, cần diễn giải blocker hoặc có nghi vấn so khớp tự động, chuyển sang đọc bằng chứng. Chỉ ghép nhãn đã đọc bằng SHA-256. Báo riêng ước lượng sau rà soát một lượt và điểm chính thức theo quy trình hai đánh giá độc lập và phân xử trong v2. Không tự tạo người chấm thứ hai. Ca thiếu bằng chứng hạ tầng ghi riêng, không điền số 0 thay cho thiếu dữ liệu.
6. Đơn vị là từng task × cấu hình, 73 ID test seed 42. So sánh trên cùng ID. Native similarity là chỉ số phụ. Ghi riêng USD thực trả, USD chuẩn hóa khi đủ bảng giá, số token và thời gian theo ledger. Không thay đổi cách chấm theo kết quả của router.
