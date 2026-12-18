# Global Dynamic MAS V3 · Kế hoạch triển khai Pilot54

> Bản lưu theo giai đoạn. Các đường dẫn trace nội bộ đã lược bỏ. Xem [báo cáo tổng hợp](TAU2_DEVELOPMENT_REPORT_VI.md) và [hướng dẫn bản công khai](TAU2_REPRODUCTION_VI.md).

## Phạm vi và giả thuyết

Chỉ chạy một nhánh V3 Dual, 54 ID đã khóa, mỗi ID một trial. 15 Airline, 15 Retail và 24 Telecom. Không gọi model trên mẫu thử khác, không chạy lại Single, V1, V2 hay ablation. Single Dual vẫn là đối chứng chính. V1 và V2 Shared dùng để tham khảo.

Câu hỏi là liệu router có chọn phân tích hoặc kiểm tra độc lập đúng lúc để giúp Executor sửa sai so với cách làm một mình. Đếm riêng việc JEV chọn vai, phản hồi đúng định dạng, phản hồi được chuyển tới Executor, sửa đổi quan sát được và kết quả chấm. Không mặc định một lượt gọi Reviewer đồng nghĩa với sửa lỗi. Đây là tập phát triển, một trial, nhiều thay đổi kiến trúc cùng lúc. Không suy ra tác động nhân quả từ so sánh này.

## Hợp đồng thực thi

1. Giữ nguyên seed 42, tiếng Anh, thứ tự task, Qwen3.5-2B trên Modal cho cả 9 vai, không thinking, nhiệt độ 0, top_p 1, 512 token. Giữ caller DeepSeek V4.1 Flash 1214 qua Together, evaluator và môi trường native như Single Dual, enforce_communication_protocol=False. Không thay cấu hình scale-to-zero của Modal.
2. JEV typesafe/jev-1.13 nhận cùng 10 lựa chọn sau mỗi lượt assistant, kể cả sau một kết quả nội bộ. Mỗi miền có Executor, Analyst, Reviewer. STOP kết thúc ngay khi JEV chọn. Không giữ vai, ép chuyển, chặn STOP, thêm verifier bắt buộc, tự sửa tool hay triển khai checklist theo task.
3. Executor được nói với khách hoặc sử dụng toàn bộ công cụ assistant của miền do JEV chọn. Giữ namespace và dispatch gốc. Phần văn bản kèm tool call được lưu trong trace nhưng không đưa vào hội thoại đã gửi khách. Chỉ chuyển tiếp hành động và kết quả thực tế khi xây lịch sử.
4. Analyst nhận policy, phát biểu của khách và cặp thao tác, kết quả tool assistant. Không thấy kết luận của Executor hay note khác. Reviewer nhận thêm những câu đã gửi khách để so sánh phương án với yêu cầu và dữ liệu gốc. Cả hai không có tool, không phát ngôn ra ngoài, không chỉ định vai hoặc quyết định STOP. Chỉ xuất finding và evidence là tham chiếu sự kiện. Lưu raw output, chỉ chuyển tiếp bản ghi hợp lệ. Không gọi lại để sửa định dạng. Tham chiếu có thật không bảo đảm nhận định đúng.
5. JEV nhìn thấy yêu cầu, lời khách gần nhất, sự kiện công khai gần đây, vai vừa làm và tình trạng các ghi chú. Không cho văn bản tự do của note điều khiển JEV. Executor xem ghi chú gần nhất mỗi loại trong miền của mình như giả thuyết cần đối chiếu. Không cung cấp ID, miền thật, thiết bị riêng của khách, điểm hay đáp án.
6. Mỗi lượt nội bộ tiêu thụ một bước trong trần 150 bước của cùng episode, không gửi tin nhắn giả vào simulator. Giữ trần 10 lỗi và 900 giây. Cùng checkpoint cho mọi worker. Kiểm tra ngân sách sau mỗi bước nội bộ. Retry chỉ cho lỗi mạng tạm thời trên cùng yêu cầu. Ghi trajectory trước khi chấm, bỏ qua mọi ID đã có điểm. Giữ và báo cáo cả các kết quả bằng 0.

## Xác minh

- Kiểm thử hoàn toàn offline bằng phản hồi giả để xác nhận 9 vai, quyền công cụ, tách nguồn, ẩn kết luận, kiểm tra trích dẫn, nhiều lượt nội bộ liên tiếp, STOP và giới hạn bước.
- Khóa protocol và SHA-256 mã runner, agent, nguồn đối chứng. Lưu quyết định, state, xác suất, chi phí, raw response nội bộ, dữ liệu được chuyển tiếp cùng kết quả native.
- Chấm đúng 54 cặp. Báo điểm theo miền, thắng/thua từng cặp, McNemar hai phía, token, phí và số lần dùng từng vai. Đọc lại các ca bất đồng, tìm bằng chứng sửa sai, lỗi lan truyền, dừng sớm và các ca không có cộng tác. Không điều chỉnh policy giữa pilot.
