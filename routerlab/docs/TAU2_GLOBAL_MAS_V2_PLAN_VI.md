# Global MAS V2 · Kế hoạch thí nghiệm trước khi chạy

> Bản lưu theo giai đoạn. Các đường dẫn trace nội bộ đã lược bỏ. Xem [báo cáo tổng hợp](TAU2_DEVELOPMENT_REPORT_VI.md) và [hướng dẫn bản công khai](TAU2_REPRODUCTION_VI.md).

Câu hỏi chính là liệu chia sẻ kết quả thực thi giữa các specialist có giúp xử lý công việc đòi hỏi nhiều năng lực hay không. Giữ nguyên Single Dual và V1. Pilot đã được dùng phát triển hệ thống, nên mọi kiểm định chỉ có tính thăm dò.

## Ba nhánh

1. Shared chạy đủ Pilot54. Dùng pool, policy và quyền V1. Tạo sổ bằng chứng từ những sự kiện công khai trong lịch sử assistant. Gắn kết quả tool với tên, đối số, nguồn, đối tượng và thứ tự lượt. Tách các phát biểu của khách về máy khỏi trạng thái thuê bao, giao dịch khỏi kết quả kiểm tra mục tiêu. Chọn dữ kiện theo chuyên môn, giữ lịch sử đầy đủ. Sau tra cứu thông tin định danh thành công có thể giữ cùng vai tối đa ba lượt kể cả lượt đầu. Mọi lần gọi JEV đều có STOP.
2. Local dùng cùng router, pool, prompt và logic. Mỗi worker chỉ nhận các cặp gọi tool và kết quả của chính vai mình, ngoài phần hội thoại chung. JEV vẫn thấy các kết quả toàn cục. Hiệu ứng đo được là giá trị của quyền xem trực tiếp bằng chứng tool của nhau, gồm cả lịch sử và bản tóm lược. Khách, lời nói của agent, router và môi trường vẫn có thể truyền thông tin gián tiếp.
3. Union cho JEV chọn miền ban đầu qua lựa chọn vai rồi khóa miền. Một worker duy nhất có đủ quyền hợp của các vai trong miền, cùng sổ bằng chứng, giới hạn và cơ hội dừng. Từ lượt định tuyến sau, JEV chỉ chọn CONTINUE hoặc STOP. Đây là đối chứng bổ sung cho MAS, không thay thế baseline. Tránh làm yếu worker đơn bằng cách cấm công cụ cần thiết.

Hai đối chứng chạy trên 12 task đã xác định ở phân tích trước, dùng công cụ tham chiếu phía assistant để phân nhóm offline. Airline 024, Retail 036, 092, 104, Telecom 006, 010, 012, 016, 018, 021, 046, 050. Không gửi đáp án, mã task, nhóm thí nghiệm hay nhãn miền cho model. Độ rộng quyền công cụ phụ thuộc cách phân quyền của dự án. Không dùng số lần đổi vai làm tiêu chí chọn mẫu.

## Phương pháp kiểm tra

Giữ seed 42, một trial, Qwen3.5-2B, caller Together, evaluator, giới hạn native và đủ 54 ID đã khóa. Chỉ khôi phục lỗi hạ tầng chưa có điểm. Lưu trạng thái định tuyến, nguồn kết quả và đầu vào bổ sung của từng vai. Ghi lại phí, lượt và token. Tách số lần định tuyến khỏi lượt worker được giữ lại.

So sánh cặp Shared với Local và Union trên 12 task bằng thắng, thua, cùng đạt, cùng trượt và McNemar chính xác. So sánh Shared với V1 và Single trên toàn pilot. Tìm trace có chuyển giao bằng chứng từ vai khác và hành động sau phù hợp, đặc biệt với cặp khác điểm. Phân biệt nhìn thấy dữ kiện, dùng lại đúng mã đối tượng và thực sự cải thiện kết quả. Một ID trùng không chứng minh quan hệ nhân quả. Ưu tiên trường hợp Shared thắng cả hai đối chứng. Nếu chỉ thắng Local thì có tín hiệu chia sẻ có ích khi đã chia vai. Nếu không vượt Union, chưa đủ lý do kết luận cần nhiều specialist. Không chọn lại lượt, không điều chỉnh theo điểm giữa chừng.
