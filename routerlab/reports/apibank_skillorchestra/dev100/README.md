# SkillOrchestra-DM trên API-Bank Train-100

Hai router dùng chung Qwen3.5-9B, cùng handbook và cùng 100 task replay. Không dùng Progress. 80 task đã cung cấp trace để ước lượng năng lực trong handbook. 20 task tách khỏi fit này cũng từng dùng trong phát triển LiteMAS. Chưa chạy tập ETP-242.

Coverage đếm task thực hiện thành công đủ các API trong fixture. Finish đếm task có câu trả lời cuối. Cột Cả hai yêu cầu cùng đạt trên một task. Các chỉ số này không kiểm chứng nội dung câu trả lời và không phải ETP.

| Router | Nhóm | Coverage | Finish | Cả hai | Dừng do lặp | Phí router | Phí worker | Tổng USD |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| jev | fit80 | 40/80 | 60/80 | 40/80 | 20 | 0.030937 | 0.025483 | 0.056421 |
| jev | validation20 | 11/20 | 14/20 | 11/20 | 5 | 0.009057 | 0.007341 | 0.016398 |
| jev | all100 | 51/100 | 74/100 | 51/100 | 25 | 0.039994 | 0.032825 | 0.072819 |
| jev | L1 | 38/66 | 49/66 | 38/66 | 16 | 0.025784 | 0.022579 | 0.048362 |
| jev | L2 | 9/17 | 13/17 | 9/17 | 4 | 0.007600 | 0.006043 | 0.013644 |
| jev | L3 | 4/17 | 12/17 | 4/17 | 5 | 0.006610 | 0.004203 | 0.010813 |
| nemotron | fit80 | 42/80 | 62/80 | 42/80 | 18 | 0.027447 | 0.026915 | 0.054362 |
| nemotron | validation20 | 11/20 | 13/20 | 11/20 | 7 | 0.006631 | 0.006479 | 0.013110 |
| nemotron | all100 | 53/100 | 75/100 | 53/100 | 25 | 0.034079 | 0.033393 | 0.067472 |
| nemotron | L1 | 38/66 | 50/66 | 38/66 | 16 | 0.022121 | 0.022635 | 0.044756 |
| nemotron | L2 | 10/17 | 11/17 | 10/17 | 6 | 0.006748 | 0.006359 | 0.013108 |
| nemotron | L3 | 5/17 | 14/17 | 5/17 | 3 | 0.005209 | 0.004399 | 0.009608 |

- coverage có 46 task cùng đạt, 5 chỉ Jev đạt, 7 chỉ Nemotron đạt và 42 cùng trượt.
- covered_and_finished có 46 task cùng đạt, 5 chỉ Jev đạt, 7 chỉ Nemotron đạt và 42 cùng trượt.

Tổng 200 lượt, 1480 phản hồi có ID riêng, 0.14029071 USD cho router và worker. Đã phát lại offline và kiểm tra toàn bộ trace. Các nhóm và cấp độ là những cách chia cùng một tập, không cộng dồn.

Windows gián đoạn ghi sổ sau 114 lượt. Đối soát 798 phản hồi với số dư trước khi tiếp tục. Đã dùng lại phản hồi lưu sẵn. Thời gian trung bình trong CSV chỉ tính lượt không phải khôi phục.

[Chi tiết](episodes.csv) · [Tổng hợp](summary.csv) · [Hash trace](locked.json) · [Thiết kế](../README.md)
