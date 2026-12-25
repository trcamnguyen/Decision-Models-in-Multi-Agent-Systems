# API-Bank · 15 ô bổ sung của LiteMAS v2

Đợt 23–24/12/2026 dùng seed 42, Qwen3.5-9B làm expert, DeepSeek V4.1 Flash 1214 làm reviewer khi cần. Mỗi ô ETP chạy 242 episode tự chủ. Mỗi ô Strict dự đoán 447 lời gọi từ lịch sử tham chiếu. Hai giao thức có mẫu số và đơn vị đánh giá riêng. Dấu gạch ngang chỉ ô ngoài đợt bổ sung.

| Phương pháp | Router | ETP trên 242 | Strict trên 447 |
|---|---|---:|---:|
| Random | Ngẫu nhiên | 167 (69,01%) | — |
| M1 · Routing Only | Nemotron | 169 (69,83%) | — |
| M1 · Routing Only | Gemini Decisions | 171 (70,66%) | — |
| M1 · Routing Only | DeepSeek | 166 (68,60%) | — |
| M2 · LiteMAS Core | Nemotron | 181 (74,79%) | 254 (56,82%) |
| M2 · LiteMAS Core | Gemini Decisions | 184 (76,03%) | 258 (57,72%) |
| M2 · LiteMAS Core | DeepSeek | 184 (76,03%) | 249 (55,70%) |
| M3 · LiteMAS + Progress | Jev 1.14 | 180 (74,38%) | — |
| M4 · LiteMAS + Progress + SR | Gemini Decisions | 202 (83,47%) | 275 (61,52%) |
| M4 · LiteMAS + Progress + SR | DeepSeek | 196 (80,99%) | 264 (59,06%) |

## Cách đọc điểm

Strict dùng trình chấm gốc trên toàn bộ 447 điểm. ETP dùng tác động thực tế và câu trả lời đã giao sau khi khóa trace. Với bằng chứng khác các lần chấm trước, 289 nhóm bằng chứng được rà soát bổ sung bằng trợ lý AI. Điểm ETP tạm thời còn cần bước chấm mù độc lập theo kế hoạch nghiên cứu. Chênh lệch M4 so với M2 bao gồm cả Progress và Structured Regeneration. Bảng này chưa kiểm định ý nghĩa thống kê.

## Ngoại lệ của đợt chạy

- Bỏ pilot trả phí theo phê duyệt. Không chạy ToolSandbox, Magentic-One, SkillOrchestra hay các ô cũ đã chọn dùng lại. Giữ prompt và giới hạn thực thi của v2.
- 84 lượt đã tiếp tục từ phản hồi lưu sẵn sau khi hết lượt thử thông thường. Trong đó có 40 điểm Strict và 44 episode ETP. Nguyên nhân ban đầu gồm 76 lỗi HTTP 429 và 8 lỗi HTTP 400. Không đổi model hoặc chọn kết quả theo điểm.
- Khi tiến trình bị ngắt đột ngột, 6 lượt ETP của L1-020 chưa có nhật ký để tiếp tục. Đã chạy lại riêng sáu lượt này theo phê duyệt, sau đó lưu phản hồi theo từng yêu cầu. Các lượt đã hoàn thành trước đó được giữ nguyên.
- Mỗi ô chỉ có một seed. Không suy rộng độ ổn định của Random từ một lần chạy.

## Chi phí và độ phủ

Tổng phí xác định được từ nhật ký là 1,916642 USD, gồm 0,489189 USD Strict và 1,423415 USD ETP trong các trace cuối cùng cùng 0,004038 USD trước gián đoạn. Còn 7 lượt gửi thiếu giá xác nhận. Chênh lệch giữa mức giảm tài khoản và chi phí ghi nhận là 4,278667 USD, chưa xác định nguồn. Không phân bổ khoản này cho các cấu hình. Trần chi được duyệt là 13,20 USD và số dư dự phòng là 0,16 USD.

Trong [results.csv](results.csv), `actual_known` là tổng phí xác định được của các trace cuối. `mean_usd` dùng bảng giá chuẩn hóa đã khóa. Ô trống thể hiện thiếu dữ liệu để tính trung bình cho cả tập. `latency_n` và `normalized_usd_n` là số mẫu đủ dữ liệu cho từng phép đo. Các lượt khôi phục giữa chừng không có thời gian chuẩn hóa đủ tin cậy. Chỉ báo trung bình khi đủ mẫu. Token được ghi đủ cho 15 ô.

Đối chiếu [từng episode ETP](etp_units.csv), [từng điểm Strict](strict_units.csv), [nhãn rà soát](review.json), [đối soát ngân sách](reconciliation.json) và [mã băm](hashes.json). Các tệp này tách riêng khỏi ma trận offline và dữ liệu v1.
