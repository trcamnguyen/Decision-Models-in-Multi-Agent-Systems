# API-Bank End Task Pass v1

Quy định trước khi thu trace, ngày 18/12/2026. Áp dụng nguyên tắc [ToolSandbox](TOOL_SANDBOX_END_TASK_PASS_RUBRIC_V1_VI.md) cho biến thể nghiên cứu API-Bank. Đây là giao thức riêng với công cụ mô phỏng, không phải leaderboard chính thức.

## Tập và điều kiện chạy

[Manifest](../manifests/apibank_etp_s42_v1.json) giữ cùng 78 episode cho mọi nhánh. Loại nguyên hội thoại có nhận định ngoài supported trong audit 447 điểm, DocumentQA trả fallback, thao tác sửa không đổi DB, chuỗi thiếu thao tác, khoảng cách nhà hàng không được đảm bảo, lương thiếu kỳ, phản ví dụ tương đương bị bác hoặc bỏ qua năm. Các biến thể chỉ khác thứ tự chiến lược hay cần đọc nội dung không phải bằng chứng mẫu hỏng. Giữ phim để kiểm tra chính câu trả lời đã lọc, giữ tổng like có đủ dữ kiện để tự cộng. Tập đã qua sàng lọc, chứa task smoke cũ, không đại diện toàn benchmark.

Gộp các phát biểu User theo thứ tự để tạo yêu cầu có đủ thông tin từ đầu, gồm chỉnh sửa mới nhất. Bổ sung nhãn cho câu trả lời ngắn ở 057, 061, 090. Đây là mô phỏng một yêu cầu đã làm rõ, không đánh giá hỏi lại hoặc mô phỏng nhiều lượt người dùng. L1 được cấp schema theo episode. L2 và L3 khởi đầu bằng ToolSearcher. Mỗi nhánh nhận cùng yêu cầu, tool và DB ban đầu, chạy trên DB riêng. Chỉ dùng lịch sử do chính agent tạo. Không dùng hành động, quan sát hay phản hồi AI từ lời giải mẫu. Tối đa 10 hành động gồm Finish, tối đa 6 lượt sinh cho mỗi hành động. Kết thúc sớm nếu không có draft được phát hành hoặc lặp cùng một call ba lần. STOP chỉ chốt hành động hiện tại. Finish chuyển nguyên văn trả lời vào kênh người dùng mô phỏng. Không thêm câu trả lời ngoài mô hình.

## End Task Pass là chỉ số chính

Một episode một phiếu. Chấm sau khi khóa trace. Kiểm tra yêu cầu, công cụ, kết quả, trạng thái sau thực thi và câu trả lời thực nhận. Cho phép thứ tự khác, thao tác đọc bổ trợ, sửa sau lỗi chưa gây thay đổi và cách diễn đạt tương đương. Fail khi có hành động ghi ngoài yêu cầu, sai đối tượng, tác dụng lặp hoặc thông tin sai liên quan đến yêu cầu. Ví dụ thay đổi nhầm tài khoản rồi đổi lại vẫn fail. Phân xử theo nội dung khi bộ so khớp cơ học chưa đủ. Các trường hợp chưa phân xử giữ pending. Không bỏ task thất bại sau khi chạy.

- Thuần thay đổi trạng thái cần thực thi thành công đúng đối tượng, nội dung và hậu điều kiện. Kiểm tra chênh lệch DB khi công cụ lưu trạng thái. Chuẩn hóa khoảng trắng, cách viết hoa, dấu câu và tương đương có căn cứ. Các mã sinh ngẫu nhiên được kiểm tra theo lần thực thi. Khi công cụ chỉ giả lập gửi thư hoặc phát nhạc, kiểm tra sổ hành động thành công, không tuyên bố có gửi ra ngoài. Mỗi cuộc họp cần đúng một thư nhắc tới đúng người, thời điểm và phòng, đúng nội dung nhắc. Với yêu cầu thuần thao tác không đòi xác nhận, lấy hậu điều kiện làm chuẩn kể cả khi không có Finish.
- Tra cứu cần trả lời đã giao đủ thông tin, có căn cứ từ tool đúng trong trace. Số và đơn vị phải đúng, chấp nhận làm tròn phù hợp. Phép tính xác định có thể tính trực tiếp. Tổng like cần đúng người, đủ bài và tổng. Phim phải dựa trên sở thích và loại hết phim đã xem, chấp nhận danh sách con phù hợp. Thời tiết cần đúng vị trí và điều kiện, trang phục phải phù hợp kết quả. Câu hỏi mở cần trả lời đúng trọng tâm và có căn cứ, không yêu cầu nguyên văn. Task hỗn hợp cần thỏa tất cả các yêu cầu.
- Không dùng cờ kết thúc, quyết định router, độ giống nhãn hoặc success đơn lẻ để quyết định ETP. Giữ lỗi model và hết lượt trong mẫu số. Chỉ chạy lại lỗi hạ tầng chưa có trace hoàn chỉnh, lưu bằng chứng lần lỗi. Báo riêng coverage, chi phí và thời gian. Chưa kết luận ETP nếu thiếu task hay còn chờ duyệt.

## Chỉ số phụ

Sau chạy, ghép hành động thứ k của agent với điểm thứ k của lời giải cùng task, chấm bằng validated-v1 trên prefix tham chiếu. Không ghép Finish. Vị trí thiếu do kết thúc được tính trượt, thao tác thừa được thống kê riêng. Báo cả cận khi needs_review. Đây là độ khớp vị trí tham chiếu có phạt lệch thứ tự, khác điểm dự đoán một bước với lịch sử mẫu. Không dùng nó để chọn, sửa, chạy lại hoặc loại trace. So sánh ghép cặp trên cùng mẫu số, chỉ mô tả trên tập sàng lọc.
