# Kế hoạch kiểm chứng cuối trên validation ToolSandbox

## Câu hỏi và phạm vi

Khi ghép hai adapter, hệ có tiếp nhận đúng lượt user mới, dừng khi user kết thúc, và tái tạo được artifact theo feedback trong ngân sách cũ hay không? Chỉ M4 với Jev, Nemotron, Gemini Decisions và DeepSeek, seed 42, đủ 13 ID validation cho từng router. Đối chiếu theo cặp (task, router) với pilot v2.1. Không chạy M3 hay test. Hai thay đổi cùng xuất hiện nên không ước lượng riêng hiệu ứng nhân quả của từng thay đổi.

## Thứ tự triển khai

1. Kiểm tra khóa v1 và v2, danh sách validation và 52 cặp duy nhất. Tách thư mục mới `runs/litemas_v2_1/ts_combined_validation_s42`, từ chối ghi đè. Lưu mã băm cấu hình, adapter và phản hồi từng episode.
2. Ghép [adapter hội thoại](TOOLSANDBOX_TURN_PLAN_VI.md) và schema phẳng trên cùng một workflow. Sau khi phát câu trả lời và còn ngân sách, chuyển quyền cho simulator. Chỉ simulator được gọi end_conversation. Khi nhận văn bản, giữ nguyên lịch sử, số bước đã tiêu và deadline. Không tự suy đoán ý định kết thúc, không đưa kịch bản ẩn vào router.
3. Giới hạn schema sinh lại sau REVISE ở báo cáo native bốn trường hoặc batch gọi tool hợp lệ theo vai trò. Giữ decoder tương thích, đếm riêng khớp schema, giải mã được và làm đúng feedback. Giữ nguyên mọi prompt kể cả chỉ dẫn SR, ghi nhận bất đồng nếu có. Giữ 12 dispatch, 16 tool, 7 tool/dispatch, 600 giây, giới hạn token, tối đa hai lượt sửa và quy tắc thử lại hạ tầng cũ.
4. Kiểm thử offline hồi quy và chạy qua môi trường native với phản hồi kiểm soát. Kiểm tra schema thực gửi, hai nhánh user, trạng thái, ngân sách và nhật ký. Phản hồi giả lập không dùng để tính ETP. Dừng trước inference nếu kiểm tra sai.
5. Chỉ chạy sau khi có phê duyệt. Trần riêng 0,50 USD cho 52 episode và giữ lại 0,16 USD. Kiểm tra số dư trước khi gửi, giữ chỗ cho mọi request đang chạy, dừng nếu chi phí không xác định. Không chạy lại episode tự động. Tách dữ liệu chấm khỏi đầu vào mô hình.
6. Kiểm tra toàn vẹn trace, đối soát chi phí, token, lượt simulator, lượt tiếp tục, lý do dừng, lỗi, giới hạn và đường đi REVISE → SR → thực thi. Chấm ETP theo rubric v1 trên bằng chứng thực tế gồm cả tool đã thực thi trước lỗi. Đối chiếu điểm native riêng. Đọc các cặp đổi kết quả và nhóm 25–32. Ghi rõ trường hợp thiếu bằng chứng.
7. Báo cáo theo router và tổng, số thắng/thua theo cặp, tỷ lệ tuân thủ, chi phí và hạn chế. Chưa chuyển sang test nếu còn lỗi truyền lượt, sai ngân sách, mất sự kiện hay sai chấm điểm. Lỗi mô hình và giới hạn thống kê được ghi riêng. Không chọn cấu hình theo điểm test.

## Trạng thái sau thực hiện

Hoàn thành 52/52 episode, không chạy test. [Báo cáo kiểm chứng](../reports/toolsandbox_sr_v21/combined/README.md) ghi nhận 22/52 ETP và bất đồng giữa REPAIR với schema phẳng. Giữ cấu hình này làm bằng chứng validation. Chưa đưa vào giao thức chính.
