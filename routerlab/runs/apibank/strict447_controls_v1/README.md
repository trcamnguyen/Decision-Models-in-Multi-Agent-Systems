# API-Bank · Strict API Call Accuracy trên 447 điểm

[Bảng tổng hợp](summary.csv) · [So sánh ghép cặp](paired.csv) · [2.682 dự đoán đã chấm](scores.csv) · [Runner đối chứng](controls.py) · [Kiểm định và chấm offline](score.py)

Mỗi cấu hình dùng cùng 447 điểm của 150 episode trong [manifest seed 42](../../../manifests/apibank_jev_s42.json). Điểm là một dự đoán API tiếp theo từ lịch sử tham chiếu, bao gồm ToolSearcher. Mỗi dự đoán phải đúng tên API và được checker gốc chấp nhận. Giữ cả 59 điểm từng bị từ chối khi phát lại lời gọi tham chiếu. Jev-LiteMAS công bố 445 điểm, chưa xác minh hai tập trùng nhau. Kết quả không đo mức hoàn thành episode.

| Expert | Cấu hình | L1 /158 | L2 /44 | L3 /245 | Đúng /447 | ACC | Số điểm có sửa | USD |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Qwen3.5-9B | Progress | 120 | 20 | 107 | 247 | 55,26% | 28 | 0,13752 |
| Qwen3.5-9B | + Instruction Only | 119 | 20 | 105 | 244 | 54,59% | 24 | 0,13853 |
| Qwen3.5-9B | + SR | 120 | 20 | 110 | 250 | 55,93% | 24 | 0,13819 |
| Ministral 3 8B | Progress | 107 | 16 | 96 | 219 | 48,99% | 50 | 0,17609 |
| Ministral 3 8B | + Instruction Only | 108 | 15 | 93 | 216 | 48,32% | 52 | 0,18120 |
| Ministral 3 8B | + SR | 109 | 15 | 108 | 232 | 51,90% | 52 | 0,18085 |

Dấu + chỉ phần bổ sung vào Progress. Cả sáu cấu hình dùng Nemotron 3.5 Decision 8B, DeepSeek V4.1 Flash review và tối đa 6 lượt sinh mỗi điểm kể cả review. Progress giữ prompt ban đầu khi được yêu cầu sửa. Instruction Only thêm chỉ dẫn sửa lỗi. SR thêm biểu diễn bằng ID và JSON. Hai dòng [SR](../strict447_sr_v1/README.md) được chấm lại từ trace đã khóa. Bốn đối chứng được chạy mới độc lập và không dùng lại phản hồi giữa các cấu hình.

So với Instruction Only, Qwen + SR có 7 điểm chuyển từ sai sang đúng và 1 điểm chuyển ngược lại. Ministral + SR có 27 điểm chuyển từ sai sang đúng và 11 điểm chuyển ngược lại. Trong đó có 19 điểm tăng và 9 điểm giảm dù cả hai nhánh Ministral đều không thực hiện sửa. Chênh lệch ròng tại những điểm có ít nhất một nhánh sửa là +5 với Qwen và +6 với Ministral. Đây là phân rã mô tả của các lượt chạy độc lập, chưa tách được tác động nhân quả của SR.

Đã đối chiếu lịch sử, prompt, ID phản hồi, ngân sách, chi phí và kết quả chấm lại SR. Có 23.699 ID riêng biệt trên sáu cấu hình. Bốn dòng mới dùng 15.807 yêu cầu thành công, không có lỗi, thời gian thu thập 13 phút 56 giây. [Sổ phí](meter.json) ghi nhận 0,633344459 USD cho bốn dòng mới. Tổng sáu dòng theo trace là 0,952386616 USD.

SHA-256 của scores.csv là `91d06a13ed0481e07ecf2ce39c6ec206e20846fb3d67378140630efafed173a6`.
