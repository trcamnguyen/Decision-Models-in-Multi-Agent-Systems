# Kế hoạch triển khai và nghiệm thu LiteMAS v1

1. Khóa [RQ và phương pháp](LITEMAS_RESEARCH_V1_VI.md), [thiết kế chung](LITEMAS_FRAMEWORK_V1_VI.md). Tách chế độ mới khỏi các runner pilot đã băm.
2. Tạo biểu diễn bản nháp chung, tính mười trường từ trạng thái nhìn thấy, cô lập trạng thái từng episode và từ chối cấu hình ngoài giao thức.
3. Nối API-Bank với etp30. Đối chiếu lại offline các quyết định trên Train-100. Giữ nguyên schema, ngưỡng ngân sách, prompt và logic release.
4. Nối ToolSandbox với workflow của benchmark. Chặn bản nháp trước khi vào dispatcher, tách reviewer khỏi simulator, cộng chi phí và lưu log riêng.
5. Nối τ² với Core, dùng evidence công khai và danh mục write. Bảo đảm chỉ bản được duyệt tới simulator và feedback không lộ ra hội thoại.
6. Kiểm tra các chế độ trên cùng đầu vào, số lần gọi, PASS, ESCALATE, ACCEPT, REVISE, giới hạn sửa, lỗi, rò rỉ, reset episode. Chạy regression của benchmark trong môi trường tương ứng. Không gọi inference hoặc ghi vào kết quả cũ.
7. Tạo manifest SHA-256 và lệnh xác minh. Kiểm tra phát hiện drift và xác minh lại sau cùng. Ghi bằng chứng trong [biên bản](LITEMAS_VERIFICATION_V1_VI.md). Khóa framework không mở một đợt chạy tính phí.

## Bàn giao cho runner

Từ thư mục routerlab, kiểm tra bằng `python -B scripts/verify_litemas_v1.py`. Mỗi worker gọi `prepare` trong đúng môi trường, sau đó gọi hàm đã gắn mode trên từng task. [Cách truyền tham số](LITEMAS_FRAMEWORK_V1_VI.md). Tạo thư mục mới theo phiên bản, benchmark, mode, checkpoint và run ID. Không ghi đè kết quả cũ. Lưu mã băm lock vào protocol đợt chạy.

Trước khi chạy chính thức, khóa danh sách ID và phân chia train/validation/test, cấp quyền dữ liệu và dịch vụ online, thiết lập trần chi, model, provider, seed, retry và giới hạn thực thi bên ngoài adapter. Kiểm tra model thực trả, lưu đầy đủ log lỗi, chi phí và trace. Kiểm định ETP sau khi đóng log. Đó là các bước của đợt thí nghiệm riêng. Không dùng kiểm thử giả lập để thay cho đánh giá chính thức.

Khóa kiểm tra nội dung file với LF chuẩn hóa, không gồm .env, kết quả, cache, môi trường cài đặt hoặc dịch vụ ngoài. Lệnh mặc định không ghi vào khóa. Nếu phát hiện drift, đối chiếu thay đổi với nguồn đã khóa trước khi tiếp tục. Không tạo lại v1 để hợp thức hóa thay đổi. Nếu thay đổi phương pháp, tạo phiên bản mới.
