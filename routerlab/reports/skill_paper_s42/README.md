# SkillOrchestra trên ToolSandbox · Đối chứng điều phối động bằng LLM

**39/73 task đạt ETP sơ bộ, tương đương 53,42%.** Đã chạy đủ test, seed 42. Kết quả thuộc bản điều chỉnh cho ToolSandbox sau khi kiểm định lần chạy trước. Không sử dụng decision model chuyên biệt, không thêm Progress, reviewer LiteMAS hay SR. LLM DeepSeek V4.1 Flash 1214 phân tích yêu cầu và đề xuất worker. Qwen3.5-9B thực thi.

[Thiết kế, nguồn và quy tắc](PROTOCOL_VI.md) · [Ma trận 48 ô](matrix.csv) · [Đối chiếu từng cặp](paired.csv) · [Từng task](corrected/test.csv) · [196 lượt điều phối](dispatches.csv) · [Sổ chi](audit.json)

## So sánh cùng 73 ID

| Phương pháp | ETP sơ bộ | Tỷ lệ | Native similarity | Token TB | Giây hữu ích TB | USD test |
|---|---:|---:|---:|---:|---:|---:|
| Single | 45/73 | 61,64% | 0,7475 | 38.682 | 25,93 | 0,2513 |
| Magentic-One | 29/73 | 39,73% | 0,5275 | 28.464 | 25,71 | 0,0973 |
| SkillOrchestra trước sửa | 15/73 | 20,55% | 0,4879 | 14.848 | 9,05 | 0,0352 |
| **SkillOrchestra sau sửa** | **39/73** | **53,42%** | **0,6682** | **23.536** | **11,74** | **0,0601** |
| M2 DeepSeek | 53/73 | 72,60% | 0,8719 | 37.886 | 27,07 | 0,1921 |
| M4 DeepSeek | 57/73 | 78,08% | 0,8749 | 38.218 | 26,42 | 0,1875 |

Nguồn đối chiếu gồm [Single, M2, M4](../toolsandbox_sr_v21/test_review1/README.md) và [hai baseline đợt trước](../controls_ds_v1/README.md). Bảng mới [đính chính mag_053](adjudication_delta.csv) vì lời nhắc trả về được tạo lúc 07h33 cùng ngày với mốc 08h38 của task. Câu hỏi yêu cầu ngày hôm trước. Cùng quy tắc được áp dụng cho skill_052 và skill_053. Giữ nguyên tệp lịch sử. Chưa chạy lại API-Bank. Nhãn SkillOrchestra trong paired.csv chỉ bản DeepSeek trước sửa.

Đã đọc 21 ca test được chuyển sang rà soát. Điểm chính thức chờ hai lượt chấm độc lập và phân xử, giữ trống trường official_etp. Thời gian và token theo ledger v2. Phí test theo usage gồm simulator. Đủ dữ liệu USD chuẩn hóa cho 47/73 task, không ngoại suy cả hàng.

## Validation và lựa chọn

| Đợt | Ứng viên theo thứ tự | ETP trên 13 task mỗi bản | Mục đích |
|---|---|---|---|
| [Chấm lại trace trước đây](legacy.csv) | 29 / 12 / 20 | 5 / 1 / 4 | Nhận diện sai lệch từ cách chọn theo native similarity bằng 1 |
| [Policy mới trước sửa trùng ID](validation.csv) | 29 / 30 / 13 | 8 / 8 / 6 | Kiểm tra ban đầu, giữ để đối soát |
| [Sau sửa trùng ID](corrected/validation.csv) | 30 / 31 / 14 | **7** / 6 / 6 | Đợt duy nhất dùng để chọn |

Bản [30 kỹ năng](corrected/book.json) có nguồn từ lần học DeepSeek trước và được phục hồi kỹ năng đã bị mất. [Bảng chọn](corrected/scores.json) khóa trước test. Chênh một task trên tập nhỏ, có ca phải diễn giải nên chưa đủ kết luận phương pháp học cũ tốt hơn. Không dùng lại handbook Gemini. Không gán mức tăng trên test cho việc học lại vì bản học lại không được chọn.

## Điều gì thay đổi?

- Bản mới đạt thêm 26 task và trượt 2 task mà bản cũ đã đạt. Trong 27 task từng dừng do router sai định dạng, bản mới đạt 20. Trong 19 task từng dừng vì lặp, bản mới đạt 6. Không còn hai kiểu dừng đó trên test mới. Có 62 lần dừng theo policy, 8 lần do simulator kết thúc và 3 lần worker chưa hoàn tất.
- Đạt 20/32 task tra cứu, 16/27 thay đổi trạng thái, 3/14 thiếu thông tin. Các lỗi còn lại gồm tự chọn vị trí sai, trả thiếu dự báo nhiều ngày và chưa thực hiện được một số thay đổi danh bạ.
- Trong 196 lượt giao việc, 112 lượt có một worker đủ điều kiện với trọng số hợp lệ, 10 lượt làm rõ và 4 lượt dùng worker do LLM đề xuất vì thiếu trọng số. Hai task đổi tiền skill_011 và skill_012 đều trả đúng sau khi dùng đường dự phòng. Ở skill_046, agent có quyền search_messages đã nhận việc và trả đúng tin nhắn.
- Có 70 lượt xếp hạng nhiều worker bằng handbook. Policy thay đổi 21 đề xuất của LLM. Trong 62 lượt, hai worker hòa điểm năng lực. Cả 70 đều chọn worker có chi phí trung bình thấp hơn. Kết quả cho thấy hệ thống thực thi tốt hơn sau một nhóm thay đổi. Chưa cô lập được đóng góp riêng của năng lực học được so với quyền tool, giá, prompt và cơ chế dự phòng.

## Chi phí và kiểm chứng

| Phạm vi mới | USD ghi nhận |
|---|---:|
| Học từ trace train đã lưu | 0,00521832 |
| Validation trước sửa trùng ID | 0,02907422 |
| Validation sau sửa trùng ID | 0,03258952 |
| Test 73 task | 0,06008178 |
| **Tổng** | **0,12696385** |

Hạn mức 0,50 USD. Số dư đầu 3,090684753 USD. Ảnh chụp ngay khi dừng là 2,965511870 USD. Kiểm tra lại sau đó còn 2,963928430 USD. Dùng tổng usage làm chi phí chính, chênh với biến động tài khoản lần kiểm tra sau khoảng 0,000208 USD. Phí ngoài OpenRouter chưa đo. Exploration đã thực hiện trong đợt trước không phát sinh chi mới.

Xác nhận 1.469 phản hồi HTTP 200 có ID riêng, 6 lần HTTP 429 không bị tính phí. Ở skill_010, hai lần 429 liên tiếp xảy ra trước lần gọi worker đầu tiên. Đã dùng lại đúng phản hồi DeepSeek bằng đối chiếu mã băm rồi tiếp tục yêu cầu còn thiếu. Đây là ngoại lệ hạ tầng với quy tắc một lần thử lại. Không chạy lại task thất bại vì mô hình. Không vượt giới hạn, tối đa quan sát được là 6 lượt giao việc, 13 tool, 7 tool mỗi lượt và 4 lượt simulator.

Chạy `python -B scripts/report_skill_paper.py` để đối soát lại từ dữ liệu gốc, mã băm, nhãn đã lưu và nhật ký chi phí. Chạy `python -B scripts/release_skill_paper.py preflight` để kiểm tra việc phục hồi kỹ năng và đối chiếu ba ứng viên với nhật ký học. Hai lệnh này chạy ngoại tuyến trong môi trường dự án. 30 kiểm thử đã qua, gồm 6 kiểm thử cho phép gộp có trùng ID.
