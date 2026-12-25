# API-Bank ETP-242 với Jev 1.14 và Qwen3.5-9B

Mỗi cấu hình chạy độc lập một lần trên 242 task. Hai cấu hình mới dùng cùng đầu vào và mã xử lý phản hồi với thí nghiệm independent242 của nhánh paper. Jev 1.14 đảm nhiệm cả ROUTE và SCREEN, Qwen3.5-9B chạy qua PrimeIntellect Flex và DeepSeek V4.1 Flash 1214 làm reviewer. Giới hạn mỗi task là 10 hành động và 30 lượt sinh nội dung, bao gồm review. Không dùng action masking. Chỉ kích hoạt cách sửa tương ứng sau REVISE.

| Cấu hình | ETP | Tỷ lệ | USD | Thắng / thua so với DeepSeek Core | McNemar hai phía |
|---|---:|---:|---:|---:|---:|
| DeepSeek Core, đã chạy trước | 188/242 | 77,69% | 0,3731 | — | — |
| Qwen + Progress + Instruction Only | 192/242 | 79,34% | 0,2219 | 21 / 17 | 0,627 |
| Qwen + Progress + Structured Regeneration | 190/242 | 78,51% | 0,2091 | 22 / 20 | 0,878 |

Khoảng tin cậy 95% cho chênh lệch ETP so với DeepSeek lần lượt là [−4,44, +8,05] và [−6,03, +8,03] điểm phần trăm. Bootstrap lấy mẫu lại 73 nhóm tác vụ, 100.000 lần với seed 42. Các giá trị p chưa hiệu chỉnh, chỉ dùng để phân tích thăm dò. Hai phương án được chọn sau khi xem kết quả Nemotron trên cùng tập test. So sánh với DeepSeek Core thay đổi cả expert và workflow. Chênh lệch quan sát được chưa chứng minh vượt trội hay tương đương. Chi phí phản ánh giá và nhà cung cấp tại thời điểm chạy.

## Kiểm tra và dữ liệu

Đã khóa mã băm và phát lại 484 trace bằng phản hồi đã lưu. Toàn bộ 9.291 phản hồi có ID riêng, khớp model và phí. Có 9.396 lần gửi yêu cầu. Tổng phí là 0,4310214 USD. Không có lượt chờ hoặc chưa xác định phí.

ETP được chấm sau khi khóa từng trace. Có 347 lượt trùng bằng chứng và đáp án hoặc trùng thay đổi trạng thái đã xác minh, 46 lượt thiếu điều kiện bắt buộc và 91 lượt được trợ lý đọc riêng. Đây là đánh giá của trợ lý, chưa có người chấm độc lập. Phát lại kiểm tra tính nhất quán của trace, không xác nhận mọi phán quyết ngữ nghĩa.

- [Kết quả từng task](paired.csv) có cột deepseek, qwen_core và nemotron. Cột nemotron ứng với cùng phương án xử lý phản hồi.
- [Tổng hợp](summary.json) gồm kết quả theo nhóm, đối chiếu cặp và chi phí.
- [Các trường hợp đọc riêng](review.json) gắn từng nhận định với mã băm trace.
- [Mốc DeepSeek Core](../core_deepseek242/paired.csv) dùng cùng 242 task.

Mã chạy và kiểm tra nằm ở `scripts/run_apibank_jev_sr242.py` và `scripts/audit_apibank_jev_sr242.py`. Cần checkout `paper-apibank/routerlab` cạnh thư mục ChatDev cùng các tệp independent242 đã khóa. Nhật ký thô ở `runs/apibank/etp242_jev114_qwen_sr`. Chạy script kiểm tra với `--replay` để kiểm tra các trace chưa có trong sổ phát lại, sau đó chạy lại không đối số để tổng hợp ngoại tuyến.
