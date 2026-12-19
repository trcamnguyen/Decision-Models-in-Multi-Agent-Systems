# Jev-LiteMAS Core · Kế hoạch triển khai và đánh giá phản hồi

Ngày 18/12/2026. [Chẩn đoán từ Pilot54](TAU2_JEV_LITEMAS_FEEDBACK_PLAN_VI.md). Mục tiêu là xác định việc giữ phản hồi sau hủy có thay đổi hành động tiếp theo của Qwen3.5-2B hay không.

## Phạm vi đã chọn trước khi chạy

Trong 54 task Core cũ, 13 có Reviewer, 10 nhận REVISE và 7 có lượt sau khi hủy. Trên 7 task này, 59/59 lượt tiếp theo chọn lại tác giả tại cùng vị trí lịch sử, thiếu feedback và lặp lệnh. 139 lượt sửa trực tiếp trên 10 task đã nhận đủ feedback. Không thay backbone, prompt sửa trực tiếp, giới hạn hai lần sửa, router JEV, Reviewer, quyền STOP hay tiêu chí chấm. Không ép expert đổi lệnh.

## Implementation plan

1. Khi hủy nháp, lưu vị trí lịch sử và số thứ tự lượt nguồn bên cạnh phản hồi riêng. Khi router đã chọn vai, chỉ thêm `received` và `withdrawal_of` nếu cùng tác giả và cùng lịch sử. Xóa dữ liệu chờ sau quyết định này. Tách điều kiện tạo prompt khỏi độ sâu sửa. Giữ nguyên đầu vào router.
2. Kiểm thử quay lại đúng vai, đổi vai, lịch sử đổi, STOP, sửa trực tiếp, cấp lại hai lượt sửa và cách ly ghi chú khỏi simulator. Đối chiếu trace cũ với lịch sử công khai đã khôi phục bằng tên công cụ phía agent và bỏ các thao tác riêng của caller.
3. Đánh giá có đối chứng tại toàn bộ 59 lượt bị ảnh hưởng. Dùng Qwen thật để sinh lại hành động có và không có feedback trên cùng đầu vào, đảo thứ tự hai điều kiện giữa các cặp. Giữ quyết định router và nội dung feedback cũ. Không gửi hành động phát lại vào môi trường. Báo cáo tỷ lệ nhận, lặp, ghi khác, hỏi/đọc, token, theo task và theo lần đầu của mỗi nhóm task × vị trí × lệnh. Đọc các hành động đổi để kiểm tra có giải quyết yêu cầu của Reviewer hay không.
4. Đối chiếu thêm bằng hội thoại mới với evaluator native. Chọn trước một task mỗi miền trong 7 task bị lỗi, lấy task có chi phí API lịch sử thấp nhất từng miền để giới hạn rủi ro hết credit. Các ID là Airline 021, Telecom 035 và Retail 038. Tổng phí API lịch sử của ba task khoảng 0,0901 USD, toàn bộ 13 task là 0,2487 USD. Không mở rộng theo kết quả. Nếu hội thoại mới không gặp lại tình huống hủy thì không dùng nó để kết luận về khả năng nhận phản hồi sau hủy.
5. Lưu trace, hash và kết quả ở thư mục riêng. Báo cáo số mẫu có thể quan sát, mọi lỗi hạ tầng và phí từng phần. Không cộng các lượt phát lại vào điểm native. Chỉ cân nhắc chỉnh nội dung hướng dẫn sửa khi dữ liệu xác nhận phản hồi đã tới nhưng lệnh vẫn lặp.
