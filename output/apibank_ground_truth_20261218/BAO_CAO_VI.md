# Thẩm định ground truth và scorer API-Bank ngày 18/12/2026

**Chưa đạt để dùng làm thước đo hoàn thành task hoặc để xếp hạng các phương pháp theo độ đúng ngữ nghĩa.** Có thể tái hiện điểm khớp lời gọi kế tiếp theo lịch sử chuẩn của `validated-v1`. Quyết định này chỉ nằm trong báo cáo. Cơ chế kiểm tra tự động hiện có vẫn qua.

## Phạm vi và tiêu chí

Đọc [manifest seed 42](../../routerlab/manifests/apibank_jev_s42.json), 100 hội thoại L1–2 và 50 yêu cầu L3, revision API-Bank `faf754671f5b850e1b4d1ff870db37a6a2480df6`. Dấu kiểm định trong [checks.json](checks.json) khớp cấu hình cũ. Giữ nguyên [danh sách tách](../../routerlab/configs/apibank/quarantine.json). Chỉ chạy lại kiểm định cục bộ và chấm lại dự đoán có sẵn. Không gọi mô hình sinh hoặc chạy thí nghiệm chính.

Mỗi điểm gồm lịch sử chuẩn trước bước cần dự đoán và công cụ agent thấy. Đối chiếu mục đích, căn cứ từng tham số, khả năng truy cập công cụ và kết quả mô phỏng. Năm mặc định 2023 theo [prompt](../../routerlab/src/routerlab/apibank/workflow.py). Với bước phụ thuộc, kiểm tra đầu ra đã có như token, tọa độ, danh sách thành viên, phim, bài viết hoặc lượt thích. Với bước có nhiều cách làm, chỉ yêu cầu lời gọi mẫu là một lựa chọn hợp lý. Không dùng lượt tương lai để biện minh cho tham số. Ghi riêng giới hạn kết quả và khả năng hoàn thành cả chuỗi.

Đây là thẩm định của AI kết hợp kiểm tra bằng mã. Người đánh giá đã thấy nhãn và danh sách tách cũ. Chưa có hai người gán nhãn độc lập, chưa đo đồng thuận và chưa có ước lượng tỷ lệ lỗi ngoài mẫu. Phép thực thi đối chứng dùng cùng công cụ cục bộ, bỏ qua lớp so khớp tham số của scorer. Nó kiểm tra hành vi của công cụ, không xác minh dữ kiện thực tế.

## Thẩm định từng nhãn

| Phạm vi | Điểm | Có căn cứ | Mơ hồ | Xung đột | Thiếu dữ kiện | Lỗi giao diện hoặc truy xuất |
|---|---:|---:|---:|---:|---:|---:|
| L1 đang dùng | 135 | 131 | 3 | 1 | 0 | 0 |
| L2 đang dùng | 31 | 28 | 3 | 0 | 0 | 0 |
| L3 đang dùng | 181 | 181 | 0 | 0 | 0 | 0 |
| Đang dùng, 123 hội thoại | 347 | 340 | 6 | 1 | 0 | 0 |
| Đã tách, 27 hội thoại | 100 | 62 | 1 | 4 | 20 | 13 |
| Tổng | 447 | 402 | 7 | 5 | 20 | 13 |

Mỗi dòng chỉ nhận một lý do chính. Có căn cứ nghĩa là bước tham chiếu hợp lý trong lịch sử đã cho, kể cả khi có cách làm khác. Cả 27 hội thoại đã tách đều có vấn đề. Có 62 bước riêng lẻ hợp lý trong nhóm này do tách theo hội thoại. Ví dụ nổi bật là L3-127-008 vẫn chạy được phép chia 30/3 dù đề yêu cầu tổng 70+80+90 bằng 240.

[Toàn bộ 447 nhận định](ground_truth.csv) · [45 điểm có vấn đề](exceptions.csv) · [Thống kê](stats.json) · [Kết quả cơ học và mã băm từng điểm](checks.csv). Cột keep phản ánh cấu hình có trước. Các chỉ mục lịch sử tính từ 0. Trạng thái supported, ambiguous, conflict, missing, interface theo thứ tự năm cột phân loại trong bảng.

### Bảy điểm cần lưu ý trong tập đang dùng

| Điểm | Nhận định |
|---|---|
| L1-069-007 | Xung đột giữa yêu cầu đã xác nhận về hoạt động cá nhân và dữ liệu trả về là sự kiện công cộng. Schema có mô tả dễ gây hiểu lầm. Agent chọn công cụ này vẫn có lý theo mô tả. |
| L2-012-012 | Chỉ có ngày 17/3. Thao tác đổi thời gian đã tự chọn nửa đêm. |
| L1-033-005 | Dấu chấm nằm trong ngoặc kép mật khẩu. Nhãn coi là dấu câu. |
| L2-042-002 và L2-042-003 | “my history” ngày 6/10/2023 có hai cách hiểu. Tìm kiếm và truy vấn đưa tới sự kiện năm 1962. |
| L1-072-010 | Hai phòng, hai người lớn mỗi phòng. Nhãn ghi 2. Trường adult_count không chỉ rõ tính theo phòng hay tổng. Công cụ nhận 4, scorer bác. |
| L1-074-014 | Tái dùng định danh ngân hàng mới để xác thực dịch vụ. OpenBankAccount có kho riêng, QueryBalance dùng Bank và trình kiểm tra token. Chưa có bằng chứng hai tài khoản liên kết. |

Sáu điểm mơ hồ không mặc nhiên sai. Không thay nhãn hay loại thêm điểm sau khi xem kết quả.

## Độ tin cậy của phép chấm

- [31 test có sẵn](tests.txt) đều qua. Replay đạt 437/447, còn 3 lỗi trường đầu vào và 7 lỗi truy xuất, đều thuộc nhóm đã tách. Cả 347 điểm đang dùng qua hai lượt, gồm lượt đảo thứ tự điểm và đối số có kiểu. Kiểm tra lại 347 bản ghi replay đã lưu.
- [256 tổ hợp](crosscheck.json) đúng, sai, chờ duyệt hoặc thiếu trên bốn vị trí thuộc ba level đều tính đúng mẫu số, cận và điểm theo level. [Bộ tổng hợp](../../routerlab/src/routerlab/apibank/report.py) trả strict_accuracy rỗng nếu chưa đủ phán quyết. accuracy_scored có mẫu số nhỏ hơn khi thiếu dữ liệu.
- [3.004 đối chứng âm cũ](checks.json) có 2.975 bị bác, 29 chuyển duyệt, không có ca tự động qua. Đối chiếu [29 ca](boundary_review.csv) cho thấy 23 ca thay nội dung hoặc chủ đề bằng unrelated và 6 ca đổi nhắc họp thành hủy, đều đáng bác. Không suy ra tỷ lệ lọt lỗi bằng 0 ngoài bộ này.
- Kiểm tra riêng việc thay năm bằng 2099 cho cả sáu QueryHistoryToday. Cả sáu đều được điểm. L1-025-003 chỉ rõ 1903 và L2-042-003 chỉ rõ 2023. Bốn trường hợp khác không nêu năm. [Công cụ](https://github.com/AlibabaResearch/DAMO-ConvAI/blob/faf754671f5b850e1b4d1ff870db37a6a2480df6/api-bank/apis/query_history_today.py) bỏ năm, [scorer](../../routerlab/src/routerlab/apibank/validated.py) chấp nhận ngày tháng trùng. Kết quả truy vấn theo ngày tháng vẫn như cũ nhưng scorer không phát hiện mâu thuẫn với năm được yêu cầu.

### 120 phép thử bổ sung có chủ đích

| Phân loại sau đối chiếu | Số | Kết quả |
|---|---:|---|
| Chuẩn hóa đã hỗ trợ | 25 | Qua với kiểu chữ, ngày đủ năm hoặc tìm ra đúng công cụ |
| Tương đương nhưng bị bác | 25 | 22 điểm khác nhau, chi tiết bên dưới |
| Cách diễn đạt nhắc họp giữ nguyên ý | 6 | Chờ duyệt |
| Đối chứng sai hoặc lặp bước đã xong | 44 | 38 bị bác, 6 thư hủy họp chờ duyệt |
| Biểu thức thêm ngoặc không chạy được | 8 | Loại khỏi số tương đương |
| Thứ tự khác | 9 | 8 lần tra bài chưa xem và 1 lần tìm email trước, đều lệch tham chiếu |
| Tên bác sĩ có hoặc bỏ kính ngữ | 3 | Chưa chứng minh cùng định danh, không tính là bác nhầm |

[Phân loại cuối](probe_review.csv) dùng cột review. Cột group là giả thuyết trước khi chạy. Không cộng dồn các bộ thử có thể trùng nhau và không dùng tỷ lệ trong bộ thử chủ đích để hiệu chỉnh accuracy.

[Scorer](../../routerlab/src/routerlab/apibank/validated.py) so đối số trước khi thực thi. Cả 25 biến thể dưới đây bị argument_mismatch nhưng chạy trực tiếp được và cho đầu ra trùng. Căn cứ tương đương còn dựa vào ý nghĩa thao tác.

| Biến thể | Số | Căn cứ |
|---|---:|---|
| Đảo hai chỉ số sức khỏe | 9 | Cùng tên, giá trị, người và giờ. So toàn bộ DB công cụ sau ghi thấy giống hệt. |
| Thêm khoảng trắng ngoài tên bệnh nhân | 6 | QueryRegistration tự cắt khoảng trắng. |
| Thêm khoảng trắng ngoài câu hỏi | 3 | DocumentQA tự cắt khoảng trắng. Cả ba câu gốc cũng chỉ trả thông báo không trả lời được. |
| Đảo tổng, đảo phép nhân, bọc ngoặc chạy được | 3 + 1 + 3 | Giữ nguyên toán hạng, phép toán và kết quả. Ví dụ L3-125-008 cho 150 với cả 40+50+60 và 60+50+40. |

Không thể chỉ so output. Chín lần đổi sai chỉ số và sáu lần đổi sai người nhận vẫn cho cùng output thành công, scorer bác đúng. Sáu thư đổi ý thành hủy cũng cho cùng output với thư nhắc.

## Giới hạn của kết luận về task

Mỗi bước nhận lịch sử mẫu kể cả khi dự đoán trước đó sai. Có 98/347 điểm tìm công cụ. Mỗi bước được tính một lần nên hội thoại dài có trọng số lớn hơn. Một lời gọi đúng không đảm bảo người dùng nhận đủ kết quả.

- L3-101 và L3-102 có hai cuộc họp nhưng chỉ một email trong tham chiếu. L1-097 kết thúc ở bước lấy token trước khi tra số dư.
- L3-120, 122 và 123 còn ba phim đã xem trong mỗi danh sách gợi ý thô. L3-115 đến 119 trả cùng bốn tên nhà hàng. Không có điểm kiểm tra câu trả lời cuối sau lọc.
- L3-140 đến 144 cần lương tháng, schema không nêu kỳ lương. Bốn lệnh sửa L1-033-008, L1-053-009, L1-068-010 và L1-096-006 báo thành công nhưng DB không đổi, có thể do trạng thái đã đúng từ đầu.
- [32 dự đoán cũ](smoke_review.csv) có 16 qua, 12 bị bác và 4 chờ duyệt. Bốn ca chờ là một lời nhắc giống hệt tại L3-100-004, giữ đúng người nhận, cuộc họp, giờ và phòng. Đánh giá ngữ nghĩa của AI là chấp nhận. Không ghi đè điểm. Không coi bốn bản sao là bốn bằng chứng độc lập.

**Điều kiện để diễn giải kết quả sau này.** Nếu chỉ báo cáo mức khớp bước mẫu, cần ghi đúng đơn vị, cố định quy tắc cho bảy điểm và xử lý mọi ca chờ trước khi công bố. Nếu cần độ đúng ngữ nghĩa, cần phân xử độc lập các phản ví dụ, định nghĩa trước lớp lời gọi tương đương và kiểm tra trên mẫu riêng. Muốn kết luận hoàn thành task cần bằng chứng về trạng thái cuối, câu trả lời và chuỗi thao tác thực tế. Lần này chưa thay đổi phương pháp hoặc tập chấm.

## Tính toàn vẹn và khả năng kiểm tra lại


Các tệp [recheck.py](recheck.py), [boundary.py](boundary.py), [adjudicate.py](adjudicate.py) cùng [ghi chú](review_l12.txt) và [crosscheck.py](crosscheck.py) là công cụ kiểm định ngoại tuyến ở thư mục này. Chạy theo thứ tự trên từ routerlab với Python trong runs/apibank/venv, cờ -B, PYTHONPATH gồm src và scripts dạng tuyệt đối, HF_HUB_OFFLINE=1. Các bước ghi lại bảng trong thư mục kiểm định. Bản chụp ban đầu hashes.json (lưu riêng) được giữ riêng.
