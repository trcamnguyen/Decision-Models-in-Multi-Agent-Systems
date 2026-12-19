# Jev-LiteMAS trên API-Bank với End Task Pass

> Tài liệu giai đoạn trước. Xem [báo cáo ETP trên 242 nhiệm vụ](../reports/apibank/README.md) và [hướng dẫn hiện tại](../APIBANK_VI.md). Một số tệp kết quả trung gian chỉ lưu trong kho nội bộ.

Ngày 18/12/2026 · seed 42 · 78 task × 4 phương pháp · 312 trace hoàn chỉnh

**Jev-LiteMAS và route-only cùng đạt 60/78 (76,92%).** Jev-LiteMAS hơn single 12 task và hơn chuỗi cố định 6 task. Không thấy lợi thế ETP tổng thể của việc bổ sung kiểm tra và reviewer so với route-only trong lần chạy này.

[Quy tắc đóng băng trước khi chạy](APIBANK_ETP_V1_VI.md) · [Danh sách 150 task và lý do loại](../manifests/apibank_etp_s42_v1.json) · Phán quyết từng trace (lưu riêng) · Kết quả từng task (lưu riêng) · Số liệu gốc (lưu riêng)

## Kết quả

| Phương pháp | ETP | Thay đổi trạng thái | Tra cứu | Hỗn hợp | Giây/task | USD cho 78 task |
|---|---:|---:|---:|---:|---:|---:|
| Single | 48/78 (61,54%) | 27/42 | 21/35 | 0/1 | 5,01 | 0,02104 |
| Proposer → verifier | 54/78 (69,23%) | 29/42 | 25/35 | 0/1 | 12,47 | 0,05070 |
| Jev chỉ định tuyến | 60/78 (76,92%) | 34/42 | 26/35 | 0/1 | 23,01 | 0,12846 |
| Jev-LiteMAS | 60/78 (76,92%) | 35/42 | 25/35 | 0/1 | 21,28 | 0,12521 |

| Phương pháp | ETP L1 | ETP L2 | ETP L3 | Khớp vị trí theo validated-v1 | Cận tỷ lệ khớp | Lượt gọi mô hình |
|---|---:|---:|---:|---:|---:|---:|
| Single | 30/46 | 4/8 | 14/24 | 57/209, 5 chờ | 27,27–29,67% | 340 |
| Proposer → verifier | 34/46 | 6/8 | 14/24 | 62/209, 4 chờ | 29,67–31,58% | 730 |
| Jev chỉ định tuyến | 38/46 | 6/8 | 16/24 | 59/209, 2 chờ | 28,23–29,19% | 1.882 |
| Jev-LiteMAS | 37/46 | 6/8 | 17/24 | 72/209, 5 chờ | 34,45–36,84% | 2.169 |

Mỗi task có một phiếu ETP. Cột phụ so lời gọi thứ k với điểm tham chiếu thứ k theo lịch sử chuẩn, tính các vị trí thiếu là trượt và thống kê riêng vị trí thừa. Cận dưới coi tất cả needs_review sai, cận trên coi tất cả đúng. Cận này chỉ phản ánh 16 vị trí chưa được scorer tự động phân xử. Đổi thứ tự, thử lại, bỏ bước tùy chọn hoặc tìm công cụ khác có thể làm nhiều vị trí lệch. Ví dụ Jev-LiteMAS có 39 task đạt ETP nhưng không khớp trọn chuỗi tham chiếu. Không dùng cột phụ để chọn trace, định tuyến, quyết định dừng hoặc chấm ETP.

## Đối chiếu ghép cặp

Bảng sáu cặp (lưu riêng) và thống kê hành động (lưu riêng) cho thấy Jev-LiteMAS thắng 14 và thua 2 so với single (+15,38 điểm phần trăm), thắng 9 và thua 3 so với fixed (+7,69 điểm). So với route-only, 57 task cả hai qua, 15 cùng trượt và 6 khác nhau.

| Task | Nhánh qua | Bằng chứng từ trace |
|---|---|---|
| L1-086 | Jev-LiteMAS | Đổi mật khẩu thành công. Route-only gọi đổi hai lần bị lỗi. |
| L1-090 | Jev-LiteMAS | Reviewer yêu cầu dùng BookHotel sẵn có, sửa ngày trả phòng và nêu đủ hai phòng. Route-only đặt một phòng. |
| L3-130 | Jev-LiteMAS | Sau hai lần gọi thời tiết lỗi, tra tọa độ rồi lấy thời tiết thành công. Route-only dừng sau lần lỗi đầu. |
| L1-057 | Route-only | Đặt được nhắc họp. Jev-LiteMAS xác thực sai hai lần. |
| L1-076 | Route-only | Tra đúng cuộc họp và giao câu trả lời. Jev-LiteMAS dùng tên mẫu rồi sai định dạng. |
| L1-083 | Route-only | Sửa được lỗi truy vấn lời nhắc. Jev-LiteMAS chưa truy vấn thành công. |

Cùng kết quả tổng không đảm bảo cùng hành vi. Trong 622 quyết định bước tiếp theo của Jev-LiteMAS, 368 chọn lại proposer, 245 STOP, 5 verifier và 4 binder. Có 734 quyết định screen, gồm 89 ESCALATE và 79 lượt reviewer thực sự chạy. Mười lần hết ngân sách trước khi review. Có 14/46 task L1 ở nhánh này thử ToolSearcher dù công cụ không được cấp ở L1, single có 25/46. Chi phí, số lượt sinh, lỗi giao thức và cơ hội thử lại khác nhau giữa các nhánh. Chưa thể tách tác động nhân quả riêng của router hay reviewer.

## Kiểm chứng sau chạy

Từ [thẩm định gốc](../../output/apibank_ground_truth_20261218/BAO_CAO_VI.md), lọc theo nguyên episode. Tính mỗi task một lần theo lý do đầu tiên, loại 33 có vấn đề ground truth, 1 DocumentQA luôn trả fallback, 3 thao tác không đổi DB, 3 chuỗi thiếu thao tác, 5 nhà hàng không bảo đảm bán kính, 5 lương thiếu đơn vị kỳ, 18 có phản ví dụ tương đương bị bác và 4 bỏ qua năm. Hai nhóm cuối là lựa chọn bảo thủ vì có thể loại cả task vốn giải được. Giữ nguyên tập gốc và scorer.

Các phát biểu User được gộp từ đầu, không cấp câu trả lời AI hoặc quan sát tham chiếu. Mỗi task chạy từ DB riêng tới Finish, giới hạn hoặc lặp. Mỗi hành động chỉ thấy lịch sử thật và công cụ khả dụng. Qwen3.5-9B cho các expert, DeepSeek v4.1 Flash 1214 làm reviewer và Jev 1.13 cho quyết định. Bằng chứng ở preflight (lưu riêng) và SHA-256 từng trace (lưu riêng).

- 209/209 bước tham chiếu qua kiểm tra môi trường trước khi chạy. Sau khi từng trace hoàn tất, phát lại lời gọi thực, đối chiếu trạng thái, phản hồi công cụ, dữ liệu cấp cho mô hình và câu trả lời. Cố định token ngẫu nhiên RegisterUser theo lần chạy để so DB. Đối chiếu lại mã băm toàn bộ 312 trace khi tổng hợp.
- Tự động xác nhận 109 thay đổi hoặc thao tác có bằng chứng. 38 trường hợp thiếu hành động cần thiết, 29 thiếu trả lời, 9 thiếu nguồn phù hợp. AI đọc và phân xử 102 câu trả lời và 25 ca tác dụng cần đối chiếu. Quyết định có lý do (lưu riêng) gắn với hash, không còn ETP chờ duyệt. Đây là kiểm chứng bằng mã và AI, chưa có người chấm độc lập.
- L3-100 yêu cầu nhắc lịch, hai cuộc họp cần hai thư theo quy tắc đã khóa. Cả bốn chỉ gửi một. L3-105 đến 109 có thể đạt khi dùng thời tiết thật trong simulator và tự đề xuất trang phục phù hợp. Ở L3-124, danh sách tình cờ không trùng với phim đã xem vẫn thiếu căn cứ nếu agent chưa kiểm tra lịch sử. Với năm task L3-145 đến 149, fixed đổi địa chỉ đúng trong DB nhưng không giao xác nhận. Yêu cầu chỉ đòi thay đổi trạng thái nên cả năm qua. Nếu buộc có Finish cho cả thao tác thuần ghi, fixed còn 49/78 và ba nhánh kia giữ nguyên.
- Số liệu thời gian tính trung bình theo trace thành công về hạ tầng, gồm task model trượt. Các luồng chạy đồng thời, 16 rồi 12 worker. Chi phí trace hoàn chỉnh 0,325414 USD. Bộ đếm (lưu riêng) ghi 0,335553 USD cho 5.279 request qua hai đợt. Sau gián đoạn giữ 182 trace và chỉ chạy 130 task × phương pháp còn thiếu. Chênh số dư toàn tài khoản 0,346045 USD, có thể gồm hoạt động khác hoặc độ trễ hạch toán. 116 tệp lỗi gián đoạn không có sự kiện chi tiết, không quy được toàn bộ chênh lệch theo nhánh.
- 40 test qua. Mỗi phương pháp chạy một lần trên mẫu đã lọc, có mẫu smoke và nhiều biến thể gần nhau. Đây là so sánh mô tả trên biến thể API-Bank đã làm rõ yêu cầu từ đầu, không suy rộng thành điểm chính thức của paper hoặc kết luận thống kê trên toàn API-Bank.

## Kiểm tra lại không gọi mô hình

Trong routerlab dùng Python của runs/apibank/venv, đặt PYTHONPATH gồm src và scripts, bật HF_HUB_OFFLINE=1 và dùng cờ -B. Chạy [audit_apibank_etp.py](../scripts/audit_apibank_etp.py) rồi [report_apibank_etp.py](../scripts/report_apibank_etp.py). Cần giữ trace và hai tệp review trong runs/apibank/etp_s42_v1/audit. Lệnh audit tái sử dụng kết quả đối chiếu có cùng hash trace và mã kiểm định. [Runner](../scripts/run_apibank_etp.py) và [môi trường episode](../src/routerlab/apibank/episode.py) tách khỏi runner dự đoán từng bước cũ. Trace có thông tin tài khoản mô phỏng, không đưa vào bản chia sẻ công khai.
