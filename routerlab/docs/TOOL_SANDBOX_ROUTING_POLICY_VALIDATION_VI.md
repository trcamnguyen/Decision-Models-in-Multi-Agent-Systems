# Đánh giá hai thay đổi policy routing trên ToolSandbox

## Thiết kế đã khóa

- Dùng PPLX Decider v1.3 27B với Qwen 3.5 9B cho các cấu hình định tuyến. Đối chứng là PPLX + bàn giao bằng chứng và single agent dùng cùng backbone. Giữ ngân sách 16 tool call mỗi task, tối đa 12 executor step, và 7 tool call mỗi dispatch đối với dynamic routing.
- Biến thể **kiểm tra bằng chứng kết thúc** đưa các quan sát được trích dẫn trong bản trả lời đang chờ vào input router và yêu cầu đối chiếu chúng với toàn bộ yêu cầu. Biến thể **chọn theo điều kiện còn thiếu** đưa điều kiện thiết bị đã khôi phục và tiến độ các dispatch gần đây vào input router. Mỗi biến thể sửa riêng cách chọn role hoặc `STOP`. Các executor và tool giữ cấu hình của đối chứng PPLX.
- Chọn trước 24 task xác nhận bằng seed 142, mỗi nhóm rubric có 8 task. Tập xác nhận tách họ scenario với các task đã dùng cho pilot và phát triển, theo tên scenario sau khi loại hậu tố biến thể đã khai báo. Trong tập xác nhận vẫn có các task gần nhau, đặc biệt là nhóm thiếu thông tin.
- Tiêu chí để thay PPLX + bàn giao được chốt trước. Thêm ít nhất 2 pass với chi phí tối đa 110%, hoặc giữ số pass trở lên và giảm chi phí ít nhất 10%. Dùng cùng [rubric ETP](TOOL_SANDBOX_END_TASK_PASS_RUBRIC_V1_VI.md) và đối chiếu từng task. [Kế hoạch đóng băng](../runs/freeze-ts-policy-20261215/study_plan.json)

## Replay trên checkpoint tự nhiên

Runner chọn 23 checkpoint trên 14 task trước khi chạy nhánh, dựa trên state và hành động đã xảy ra. Trong số đó, 10 đến từ pilot PPLX, 3 đến từ trace phát triển PPLX mới và 10 đến từ trace Gemini dùng cùng harness và executor, dùng để bổ sung các tình huống hiếm. Nhánh gốc giữ quyết định đầu của trace nguồn. Sau hành động đầu, hai nhánh đều dùng PPLX.

Các checkpoint gồm 5 ca tiếp tục dù có phản hồi chờ gửi, 4 ca sau khi phục hồi, 1 ca còn điều kiện thiết bị đang chặn, 2 ca chọn role có inventory trống và 11 ca lặp khi chưa tiến triển. Ngân sách tool, executor, hội thoại và world state được nhân bản trong từng cặp. Truy vấn API hoặc simulator cùng đầu vào có thể dùng lại phản hồi đã lưu. Giới hạn thời gian bắt đầu tại checkpoint. Các ca có thao tác tạo record với ID ngẫu nhiên trước checkpoint được loại khi chọn để replay có thể khớp với trace. [Danh sách và nguồn checkpoint](../runs/freeze-ts-policy-20261215/analysis/checkpoints/checkpoint_plan.json)

Cả hai phía đạt **4/23 ETP**. Bốn cặp cùng pass, 19 cặp cùng fail và không có cặp đổi nhãn pass/fail. Ba checkpoint trong số các cặp fail đã có minefield ngay ở prefix. Bốn nhãn ưu tiên còn lại đều dựa vào chi phí giữa hai nhánh cùng pass. Hai nhãn ủng hộ `STOP` sau khi tool đã đổi đúng liên hệ. Hai nhãn ở hai checkpoint của cùng ca Giáng sinh có hướng chi phí khác nhau. Chi phí phần chạy tiếp là 0,01888 USD cho hành động gốc và 0,02017 USD cho hành động thay thế. [Bảng chấm checkpoint](../runs/freeze-ts-policy-20261215/analysis/checkpoint_results.json)

Cần kiểm tra nội dung bằng chứng trước khi quyết định dừng. Hai checkpoint tra thành phố có bản nháp nói San Francisco trong khi tọa độ thuộc Cupertino. Dừng ở đó chuyển một bản nháp sai thành câu trả lời đã gửi. Ngược lại, hai checkpoint chỉnh sửa liên hệ có tool write đúng người và giá trị nên có thể dừng mà giữ được ETP.

Lặp riêng hai cặp về kiểm tra thành phố và phục hồi điều kiện thiết bị. Cả hai vẫn không có nhánh pass. Một cặp tra đường đến Golden Gate Bridge gặp timeout API bản đồ. Cả cặp được chạy lại, giữ nguyên router state, và hai nhánh sạch timeout vẫn cùng fail. Dùng cặp chạy lại trong bảng chính. [Các lượt thử độ lặp lại](../runs/freeze-ts-policy-20261215/analysis/checkpoint_repeat_results.json)

## Xác nhận end-to-end

| Phương pháp | ETP | Đổi trạng thái | Tra cứu | Thiếu thông tin | Similarity | Chi phí USD |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Single agent | 10/24 | 4/8 | 4/8 | 2/8 | 0,6066 | 0,06024 |
| PPLX + bàn giao bằng chứng | 12/24 | 7/8 | 5/8 | 0/8 | 0,6234 | 0,01869 |
| PPLX + kiểm tra bằng chứng kết thúc | **13/24** | 7/8 | 5/8 | 1/8 | **0,6933** | 0,02221 |
| PPLX + chọn theo điều kiện còn thiếu | 10/24 | 7/8 | 3/8 | 0/8 | 0,5840 | 0,02011 |

- **PPLX + bàn giao là lựa chọn cho đánh đổi hiện tại.** So với single agent, cấu hình này thêm hai pass và giảm 69,0% chi phí mô hình trace ghi nhận. Cấu hình kiểm tra kết thúc có ETP cao nhất, thêm một pass so với PPLX + bàn giao nhưng tăng 18,8% chi phí. Cả hai thay đổi policy đều chưa đạt tiêu chí thay đối chứng PPLX đã chốt.
- **Chênh lệch một pass nằm ở ca thiếu công cụ xóa liên hệ.** Cả hai lượt đều chọn transactional executor rồi `STOP`. Executor trên lượt dùng policy kết thúc tạo được phản hồi về công cụ xóa vắng mặt, còn executor trên lượt đối chứng chỉ báo còn blocker. Chuỗi hành động giống nhau, nên chưa có bằng chứng quy pass này cho một quyết định routing khác. Cả ba cấu hình PPLX đều có 0 lần dispatch verifier khi đã có phản hồi terminal chờ gửi trên tập xác nhận.
- **Ít lặp hơn đi cùng hai ca tra cứu tụt ETP.** Policy tiến độ giảm số lần lặp cùng role sau dispatch không tiến triển từ 30 xuống 16, nhưng thêm hai task fail. Một ca trả rằng hộp tin trống sau lượt tìm kiếm, và một ca có kết quả tool AAPL rồi dừng khi chưa gửi đáp án.
- **PPLX và single agent có thế mạnh khác nhau.** Single agent đạt 2/8 ở nhóm thiếu thông tin và có ca gửi lặp cùng tin nhắn 16 lần. Các cấu hình PPLX đạt 7/8 ở nhóm đổi trạng thái và vẫn vướng các ca thiếu capability. Một lookup bản đồ của single agent bị timeout trong task thiếu hẳn công cụ thời tiết. Ca đó được chấm theo blocker mà hệ thống thực sự cần nêu.

Chi phí cộng phí router, executor và user simulator ghi trong trace. PPLX ở tier dùng cho thí nghiệm ghi phí router bằng 0. Các kết quả mô tả 24 task giữ riêng, chưa đủ để kết luận chênh lệch ngoài tập. [Kết quả từng task](../runs/freeze-ts-policy-20261215/analysis/validation_results.json)

## Quyết định sau vòng thử nghiệm

Giữ PPLX + bàn giao bằng chứng làm cấu hình tham chiếu cho ToolSandbox. Hai policy vẫn có thể bật độc lập bằng `workflow.routing_review` với giá trị `terminal` hoặc `progress`. Bộ kiểm thử ToolSandbox đạt 61 bài pass.

Các cặp replay hiện cung cấp nhãn tiết kiệm chi phí, với chất lượng ETP bằng nhau trong từng cặp. Hướng ưu tiên từ trace là tách trạng thái có kết quả tool khỏi trạng thái có câu trả lời gửi được, và tách truy vấn không có bản ghi khớp khỏi kết luận rằng dữ liệu không tồn tại. Ca AAPL có bằng chứng đúng nhưng thiếu dự thảo để gửi. Ca tin nhắn gần nhất bị chấm fail vì các truy vấn dùng mốc dưới là thời gian hiện tại rồi suy ra lịch sử tin nhắn trống. Đây là hai lỗi có thể kiểm tra trực tiếp trước vòng thu nhãn tiếp theo.
