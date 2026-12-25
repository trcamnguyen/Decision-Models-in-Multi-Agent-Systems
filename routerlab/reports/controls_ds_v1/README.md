# ToolSandbox · Magentic-One và SkillOrchestra với DeepSeek

[Ma trận mới](matrix.csv) · [Tổng hợp](summary.csv) · [Từng task](episodes.csv) · [Đối soát](audit.json) · [Cấu hình chung với API-Bank](../../docs/TOOLSANDBOX_CONTROLS_DS_VI.md)

Cả hai baseline đã hoàn thành 73/73 ID test, seed 42. Điều phối và học dùng DeepSeek V4.1 Flash 1214. Worker dùng Qwen3.5-9B PrimeIntellect Flex. Giữ giới hạn 12 lượt giao việc, 16 lần gọi tool, tối đa 7 lần mỗi lượt, 4 lượt simulator và 600 giây mỗi episode. Không dùng kết quả Gemini lịch sử để lấp ô. Không thay đổi prompt hay sửa đầu ra sau khi xem điểm.

## Kết quả test

| Hệ | ETP sơ bộ | Tỷ lệ | Native similarity | Token TB | Giây hữu ích TB | USD test thực ghi |
|---|---:|---:|---:|---:|---:|---:|
| Single | 45/73 | 61,64% | 0,7475 | 38.682 | 25,93 | 0,2513 |
| Magentic-One | 30/73 | 41,10% | 0,5275 | 28.464 | 25,71 | 0,0973 |
| SkillOrchestra | 15/73 | 20,55% | 0,4879 | 14.848 | 9,05 | 0,0352 |
| M2 DeepSeek | 53/73 | 72,60% | 0,8719 | 37.886 | 27,07 | 0,1921 |
| M4 DeepSeek | 57/73 | 78,08% | 0,8749 | 38.218 | 26,42 | 0,1875 |

Single, M2 và M4 lấy từ [đợt trước](../toolsandbox_sr_v21/test_review1/README.md). Cùng ID, khác thời điểm gọi dịch vụ và mô phỏng. [Đối chiếu cặp](paired.csv) ghi M4 đạt và Magentic-One trượt trên 28 task, chiều ngược lại là 1. Với SkillOrchestra, hai số lần lượt là 44 và 2. [Theo nhóm](groups.csv), hai baseline mới đạt 12 và 6 trên 32 task tra cứu, 17 và 7 trên 27 task thay đổi trạng thái, 1 và 2 trên 14 task thiếu thông tin. M2 và M4 trong hai CSV này đều dùng DeepSeek.

Theo [ETP 1.1](../../docs/TOOLSANDBOX_ETP_1_1_VI.md), 32 ca cần đọc bổ sung có [phiếu sơ bộ](screen.csv). Cột chính thức còn trống, cần hai lượt chấm độc lập và phân xử. Dùng riêng [bằng chứng](evidence.jsonl) và [phiếu trống](template.csv) cho người chấm. Hai ca mag_050 và mag_060 trả đúng theo tham chiếu sau khi simulator tiết lộ đáp án. Nếu yêu cầu thêm bằng chứng tự tra cứu trong hai ca này thì Magentic-One còn 28/73. Đây chỉ là kiểm tra độ nhạy.

## Hành vi cần lưu ý

- Magentic-One có 14 lượt worker và 3 lượt điều phối kết thúc vì hết token. Trong 17 episode này, một thao tác đã đạt hậu điều kiện trước khi dừng. Có 21 episode kết thúc khi simulator dừng, 20 trong số này trượt. Nhiều câu hỏi về nhiệt độ được đáp lại bằng yêu cầu làm rõ địa điểm nhưng không có kết quả cuối cùng.
- SkillOrchestra dừng 27 lần vì đầu ra điều phối không hợp lệ. Có 13 bộ trọng số toàn số 0, 10 bộ rỗng, 3 lần dùng tên worker thay cho mã kỹ năng và 1 lần dùng mã thuộc mode khác. Trong 27 ca này, skill_067 vẫn đạt vì trạng thái Wi-Fi đã đúng. Có thêm 19 ca dừng vì lặp, đều trượt. Tổng cộng 45/58 ca trượt kết thúc theo hai cách trên. Ví dụ skill_011 và skill_012 có kết quả đổi tiền nhưng thiếu trọng số hợp lệ để chuyển sang trả lời.
- Cùng quy tắc chọn worker với API-Bank yêu cầu mã kỹ năng hợp lệ và trọng số dương. Danh mục 12 kỹ năng khá hẹp, đặc biệt khi cần sửa danh bạ hoặc trả lời về tiền tệ. Trace cho thấy vướng mắc khi kết hợp router với handbook này. Kết quả chưa tách được tác động của adapter, độ phủ kỹ năng và năng lực mô hình. Thời gian thấp cũng phản ánh nhiều lần dừng sớm.

## Học và chọn handbook

Đã chạy Magentic-One trước rồi mới thực hiện [exploration](exploration.csv) trên 43 ID train. Có 43 nhánh gốc và 72 nhánh thay worker. Hai task chỉ hỏi làm rõ nên không có cặp. Trong CSV, ô trống là không có cặp, 0 là cùng kết quả, 1 là khác kết quả theo tiêu chí native similarity bằng 1.

| Mode | Cặp | Cặp có kết quả khác nhau |
|---|---:|---:|
| Search | 22 | 4 |
| Act | 5 | 1 |
| Verify | 15 | 0 |
| Answer | 30 | 0 |

Học từ 43 task với phân chia nội bộ 31/12 cho bước lập và đánh giá hồ sơ. Có 8 hồ sơ worker và 29 kỹ năng sau tinh chỉnh. Chỉ 5/72 cặp khác nhau về kết quả toàn quỹ đạo. Dữ liệu này cung cấp ít bằng chứng để phân biệt các worker, nhất là verify và answer. Chọn trên 13 ID validation riêng biệt, đánh giá cả 3 bản, tổng 39 lượt. Không dùng test để học hoặc chọn.

| Số kỹ năng | Native similarity bằng 1 | USD trung bình mỗi task hợp lệ |
|---|---:|---:|
| 29 | 4/13 | 0,00092122 |
| **12** | **4/13** | **0,00067278** |
| 20 | 4/13 | 0,00082511 |

[Điểm chọn](scores.json) dùng tỷ lệ đạt trừ 0,1 nhân chi phí trung bình của các phản hồi được sử dụng. [Handbook 12 kỹ năng](book.json) có chi phí thấp nhất khi ba bản bằng điểm chất lượng. Bản này đã khóa trước test. Không diễn giải 4/13 là ETP.

## Sổ chi và ngoại lệ

| Giai đoạn | USD có dữ liệu usage |
|---|---:|
| Magentic-One test | 0,09729704 |
| Exploration | 0,06632213 |
| Học | 0,00660761 |
| Chọn trên validation | 0,03144852 |
| SkillOrchestra test | 0,03524887 |
| **Tổng** | **0,23692417** |

OpenRouter giảm từ khoảng 3,327766 xuống 3,090684753 USD, tương ứng khoảng **0,237081 USD**. Hai lần mất phản hồi không có phí riêng xác minh được. Chênh lệch với tổng usage khoảng 0,000157 USD. Đã giữ dự phòng đủ 0,05 USD cho hai yêu cầu đó trong suốt đợt chạy. Tổng kể cả dự phòng là 0,286924 USD trên trần 1,50 USD. Chi phí ngoài OpenRouter chưa được đo. Phí test gồm simulator. Token và thời gian hữu ích tính theo phạm vi ledger v2. USD chuẩn hóa chưa đủ dữ liệu cho cả hàng, mới có 68/73 và 66/73 task, nên để trống.

Đã kiểm tra 3.169 phản hồi HTTP 200 có ID riêng. Tất cả 15 lần HTTP 429 và hai lần mất phản hồi đều thuộc validation. Theo ngoại lệ đã duyệt, giảm từ 5 xuống 2 tiến trình, tiếp tục riêng yêu cầu 429 khi hết lần thử. Hai task val0_001 và val0_002 dùng lại quyết định đầu tiên. Hai task val1_008 và val1_012 mất phản hồi ở lần gửi đầu tiên, được dùng lần thử lại thông thường sau khi xác minh ngoại tuyến 17 và 5 phản hồi trước đó. Mã băm các yêu cầu phải trùng trước khi tiếp tục. Không thay các phản hồi hợp lệ. Cả hai lượt test đều không có yêu cầu thất lạc hay HTTP 429.

## Kiểm chứng

Chạy `python -B scripts/report_control_series.py` từ routerlab trong môi trường dự án để kiểm tra sổ chi, dấu băm, giới hạn, cặp exploration và tái tạo CSV từ bằng chứng cục bộ. Dữ liệu gốc ở `runs/litemas_v2_1/ts_controls_ds_v1`. [Ma trận](matrix.csv) có 39/48 ô có điểm gồm 4 ô lịch sử, 6 ô ToolSandbox chờ chạy lại, 1 ô SkillOrchestra API-Bank chờ bổ sung và 2 ô M3 hoãn. Giữ nguyên ma trận gốc của đợt ts-review-1.
