# API-Bank · Strict next API call · Progress + Structured Regeneration

Chấm trên 150 episode, 447 điểm dự đoán theo [manifest seed 42](../../../manifests/apibank_jev_s42.json). Tập cục bộ có 83 episode L1, 17 L2 và 50 L3. [Paper Jev-LiteMAS, mục C.3](https://arxiv.org/html/2610.21411v2) sử dụng 445 điểm. Chưa xác minh hai danh sách episode trùng nhau.

| Chỉ số | Qwen3.5-9B | Ministral 3 8B |
|---|---:|---:|
| Strict accuracy | 250/447 (55,93%) | 232/447 (51,90%) |
| L1 | 120/158 (75,95%) | 109/158 (68,99%) |
| L2 | 20/44 (45,45%) | 15/44 (34,09%) |
| L3 | 110/245 (44,90%) | 108/245 (44,08%) |
| ToolSearcher | 45/129 (34,88%) | 59/129 (45,74%) |
| API khác | 205/318 (64,47%) | 173/318 (54,40%) |
| Điểm có sửa sau REVISE | 24 | 52 |
| Lượt sửa | 25 | 58 |
| Đúng trong số điểm có sửa | 16/24 | 28/52 |
| Điểm dùng hết 6 lượt sinh L1 / L2 / L3 | 1 / 3 / 182 | 0 / 8 / 165 |
| Chi phí theo trace (USD) | 0,138187831 | 0,180854327 |

Cả hai đúng 186 điểm, cùng sai 151 điểm. Chỉ Qwen đúng 64 điểm, chỉ Ministral đúng 46 điểm. Thiết kế này so sánh hai expert backbone trong cùng workflow. Chưa đo tác động riêng của SR vì chưa có đối chứng không SR theo giao thức 447 điểm.

Mỗi điểm nhận lịch sử tham chiếu trước lượt API cần dự đoán và schema công khai, gồm công cụ tìm được trong lịch sử. Giới hạn 6 lượt sinh kể cả reviewer, không có hành động Finish. Nemotron 3.5 Decision 8B chạy SCREEN và ROUTE. DeepSeek V4.1 Flash review khi được yêu cầu. Khi có REVISE, expert sinh lại toàn bộ hành động dưới dạng JSON với ID công cụ và tham số. Bộ chuyển đổi không tự sửa giá trị. [Runner](run.py) sử dụng mã nhánh paper tại thư mục chỉ định qua biến môi trường APIBANK_PAPER_ROOT. Kiểm tra định dạng và tên API rồi gọi checker gốc qua native.score. Mỗi điểm có trọng số bằng nhau. Mọi điểm đều được giữ, kể cả 59 điểm mà lần phát lại lời gọi tham chiếu trước đây bị từ chối.

[Điểm từng lượt](scores.csv) · [Cấu hình](spec.json) · [Chi phí](meter.json)

Đã kiểm tra 894 dự đoán, 7.892 mã phản hồi riêng biệt, 1 yêu cầu lỗi đã thử lại. Thu thập mất 409 giây. Tổng phí theo trace là 0,319042158 USD. Chênh lệch số dư tại lúc kết thúc là 0,317766859 USD. Chưa xác định nguyên nhân lệch 0,001275299 USD. Các file nhật ký chứa dữ liệu mô phỏng của benchmark, chỉ lưu cục bộ.

SHA-256 của scores.csv là `4f08ad5bdc565727055898abde9b2d7f353ee49120abf000f375ce44f4c45c5d`.
