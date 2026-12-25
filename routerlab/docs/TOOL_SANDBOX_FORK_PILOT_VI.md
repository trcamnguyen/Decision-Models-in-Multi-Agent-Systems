# Thử hai quyết định định tuyến từ cùng trạng thái trên ToolSandbox

## Phương pháp

- Chốt 12 checkpoint từ trace PPLX Decider v1.3 27B dùng bản bàn giao bằng chứng, seed 42. Có bốn checkpoint cho mỗi nhóm và 11 task riêng biệt. Hai checkpoint của task Golden Gate Bridge ghi nhận hai thời điểm khôi phục khác nhau. [Danh sách checkpoint](../manifests/toolsandbox_fork12_pplx_s42.json)
- Phát lại các lượt executor, hội thoại và thao tác trong prefix. Khôi phục thao tác ghi trong môi trường ToolSandbox và phát lại kết quả đọc đã lưu. Kiểm tra router state theo trace gốc rồi nhân bản hội thoại, trạng thái môi trường và ngân sách executor/tool. Hai nhánh trong mỗi cặp có cùng checksum trước điểm rẽ. Giới hạn thời gian được tính từ điểm rẽ vì trace cũ chỉ lưu thời gian toàn episode. Khi khởi tạo lại scenario trong tiến trình khác, ToolSandbox sinh lại một số timestamp nền theo thời điểm khởi tạo.
- Cố định hành động đầu theo danh sách đã chốt. Sau đó cả hai nhánh dùng cùng PPLX Decider và Qwen 3.5 9B. Đồng hồ công cụ giữ cố định trong cặp. Hai nhánh dùng chung phản hồi đã ghi khi lời gọi API hoặc đầu vào của user simulator trùng nhau. Dữ liệu tool ngoài checkpoint vẫn có thể khác khi truy vấn khác.
- Chấm end-task pass theo rubric của pilot 30, gồm cả lịch sử trước điểm rẽ. Chỉ cộng chi phí mô hình sau điểm rẽ. Quyết định được gán tại điểm rẽ có giá 0 trong phép tính, và PPLX tier được sử dụng cũng ghi phí router bằng 0. Chi phí user simulator cho phản hồi dùng lại được giữ theo mức một nhánh chạy độc lập. [Rubric](TOOL_SANDBOX_END_TASK_PASS_RUBRIC_V1_VI.md) · [Mã runner](../scripts/run_toolsandbox_forks.py)

## Kết quả trên 12 checkpoint

| Tình huống | ETP với lựa chọn gốc | ETP với lựa chọn thay thế | Gốc tốt hơn về ETP | Thay thế tốt hơn về ETP | Cả hai pass | Cả hai fail |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| STOP hoặc gọi verifier | 3/4 | 3/4 | 0 | 0 | 3 | 1 |
| Sau khi sửa điều kiện thiết bị | 1/4 | 0/4 | 1 | 0 | 0 | 3 |
| Hỏi người dùng hoặc gọi specialist | 0/4 | 1/4 | 0 | 1 | 0 | 3 |
| **Tổng** | **4/12** | **4/12** | **1** | **1** | **3** | **7** |

Chọn nhánh có ETP cao hơn, rồi dùng chi phí để phân xử khi cả hai cùng pass. Quy tắc này tạo được năm cặp có lựa chọn ưu tiên, gồm bốn cặp ưu tiên hành động gốc và một cặp ưu tiên hành động thay thế. Bảy cặp còn lại có hai nhánh fail, nên chưa có nhãn hành động tốt hơn. [Kết quả và nhãn theo state](../runs/freeze-ts-forks12-pplx-20261215/analysis/results.json)

Tổng chi phí từ điểm rẽ là **0,008001 USD** với lựa chọn gốc và **0,014215 USD** với lựa chọn thay thế. Lựa chọn gốc dùng 19 lượt executor và 22 tool call. Lựa chọn thay thế dùng 27 lượt executor và 39 tool call. Các số này mô tả tập checkpoint đã chọn với một rollout cho mỗi nhánh.

- **Dừng khi đáp án đã đủ bằng chứng.** Với ba checkpoint sạch trong nhóm terminal, gọi verifier giữ nguyên đáp án và ETP, tốn thêm ba lượt executor và 0,00196035 USD. Ca thứ tư đã gọi phép tính ngày tới Giáng sinh với hai mốc giống nhau trước điểm rẽ, vi phạm minefield của scenario. Hai nhánh đều giữ lỗi trong lịch sử.
- **Chọn role theo điều kiện còn thiếu.** Sau khi Wi-Fi đã bật, gọi world-information retriever cho ca Giáng sinh trả được số ngày. Nhánh gọi lại role thiết bị lại tắt Wi-Fi và fail. Ở ca xác định Cupertino, cả hai nhánh dành bốn lần gọi cho reverse geocoding trong khi Wi-Fi tắt, rồi kết thúc sau khi bật Wi-Fi mà chưa trả tên thành phố.
- **Cùng một lỗi executor có thể xuất hiện sau hai đường định tuyến.** Ở checkpoint Golden Gate Bridge sau khi bật Location Services, cả hai nhánh tính được khoảng 68 km bằng tool rồi diễn giải thành 68 dặm. Ở hai ca nhắc nhở, cách chọn vai trò đầu tiên có thay đổi hội thoại và số lần ghi, nhưng hậu điều kiện vẫn sai do sai ngày hoặc thiếu nội dung.
- **Một thay đổi quyết định giúp ca thiếu thông tin.** Hỏi người dùng trước rồi gọi world-information retriever giúp ca nhiệt độ thứ Sáu gửi được giải thích về công cụ thời tiết vắng mặt. Nhánh khởi đầu bằng world-information retriever dừng mà chưa gửi lời giải thích. Đây là một ca pass trên bốn checkpoint của nhóm.

Checkpoint Golden Gate Bridge sau khi bật Wi-Fi có một nhánh timeout ở API bản đồ. Chạy lại cả cặp trên cùng router state và đồng hồ, rồi lấy cặp đã chạy hết với truy vấn bản đồ trả kết quả rỗng ở cả hai nhánh. Kết quả ETP của cặp vẫn là hai fail.

## Kiểm tra ngoài pilot

Bốn task ngoài pilot được chọn theo các kiểu truy vấn khác nhau gồm trạng thái cellular, tên liên hệ theo quan hệ, số điện thoại người gửi tin và số ngày đến Giáng sinh. Tạo trace mới bằng cùng cấu hình, rồi so `STOP` với gọi thêm verifier tại thời điểm đã có câu trả lời đúng và bằng chứng hỗ trợ. Cả hai lựa chọn đạt **4/4 ETP** và giữ cùng câu trả lời. Verifier thêm bốn lượt executor, ba tool call và **0,00106428 USD** tổng cộng từ điểm rẽ. [Kết quả từng nhánh ngoài pilot](../runs/freeze-ts-forks12-pplx-20261215/analysis/holdout_results.json)

Đây là kiểm tra có điều kiện trên các checkpoint đã đủ bằng chứng, theo chính các task mà PPLX đã chọn `STOP`. Kết quả xác nhận giá trị của những quyết định kết thúc này. Để đo mức tiết kiệm của một policy mới, cần một tập khác có các ca router đang gọi verifier sau khi đã đủ bằng chứng.

## Hướng tiếp theo cho dữ liệu routing

Ưu tiên thu thêm checkpoint có bằng chứng terminal đúng nhưng router vẫn gọi verifier, rồi thử nhánh `STOP` để đo phần chi phí thực sự có thể cắt. Với thiết bị, thu các state có phân biệt rõ điều kiện nào đã được sửa và điều kiện nào còn chặn thao tác. Giữ nhãn ưu tiên theo ETP trước, chi phí sau, và giữ riêng các cặp hai nhánh fail để chẩn đoán lỗi executor hoặc khả năng công cụ. Năm cặp có ưu tiên trong pilot là ví dụ để kiểm tra quy tắc chấm và chọn state cho vòng kế tiếp.
