# Jev-LiteMAS Core so với Global Single Dual

> Tài liệu theo giai đoạn. Xem [kiến trúc chung Jev-LiteMAS](TAU2_DECISION_MODELS_VI.md) và [kết quả Global200](TAU2_GLOBAL200_RESULTS_VI.md) để biết quyết định hiện tại.

> Bản lưu theo giai đoạn. Các đường dẫn trace nội bộ đã lược bỏ. Xem [báo cáo tổng hợp](TAU2_DEVELOPMENT_REPORT_VI.md) và [hướng dẫn bản công khai](TAU2_REPRODUCTION_VI.md).

**Kết luận trên Pilot54.** Core giảm số task gặp lỗi tool của agent từ 20 xuống 9 và tổng số token phía hệ thống phục vụ từ 19,56 xuống 17,54 triệu. Core đạt 37/54, thấp hơn Single 40/54. Nhánh review đã nhận và trả được feedback trước khi ghi. Chưa có bằng chứng nhánh này giúp thắng Single trên một task. Chưa nên mở rộng quy mô.

[Thiết kế](TAU2_JEV_LITEMAS_DESIGN_VI.md) · [Kế hoạch](TAU2_JEV_LITEMAS_PLAN_VI.md) · [Dữ liệu 54 cặp](../reports/tau2/pilot54.csv) · [Tổng hợp](../reports/tau2/summary.json)

## Điều kiện so sánh

Giữ Single Dual đã đóng băng và các lần chạy V3.1, V3.2. Đã kiểm tra hash, tập ID, revision, công cụ, seed 42, một trial mỗi ID. Cùng 15 Airline, 15 Retail và 24 Telecom. Hội thoại được sinh riêng nên có thể khác nhau dù cùng seed. Pilot đã nhiều lần dùng để phát triển. Các kiểm định dưới đây là thăm dò, chưa hiệu chỉnh đa so sánh. Một số ID dùng chung mẫu đề nên giả thiết các cặp độc lập cũng có giới hạn.

Ba expert Qwen3.5-2B trên một endpoint Modal. JEV chọn expert hoặc STOP và sàng lọc 19 loại thao tác ghi. DeepSeek V4.1 Flash 1214 qua Together làm LLM Reviewer độc lập, dùng cùng model với caller nhưng không nhận dữ liệu riêng của caller. LLM chấm điểm native vẫn tách riêng. Chạy Core, không thêm Transaction hoặc Diagnostic Specialist và không thay cơ chế STOP. Không dùng lại trajectory Single làm input. Protocol

## Kết quả native và tài nguyên

| Chỉ số | Single | V3.1 | V3.2 | Core |
|---|---:|---:|---:|---:|
| Airline | 8/15 | 10/15 | 9/15 | 8/15 |
| Retail | 9/15 | 9/15 | 8/15 | 9/15 |
| Telecom | 23/24 | 24/24 | 23/24 | 20/24 |
| Tổng đạt | 40/54 | 43/54 | 40/54 | 37/54 |
| Tỷ lệ | 74,07% | 79,63% | 74,07% | 68,52% |
| Lần gọi tool phía agent có kết quả | 426 | 393 | 404 | 452 |
| Lỗi tool của agent | 61 | 14 | 20 | 18 |
| Task có lỗi tool của agent | 20 | 11 | 13 | 9 |
| Tool sai miền | 33 | 1 | 5 | 6 |
| Task chạm max_steps | 0 | 0 | 0 | 4 |
| Task gọi chuyển người thật | 17 | 10 | 12 | 18 |
| Lượt gọi Qwen | 975 | 878 | 910 | 1.132 |
| Token Qwen | 19.564.994 | 7.661.469 | 7.968.516 | 10.555.396 |
| Token Qwen + điều phối + review | 19.564.994 | 10.127.691 | 10.793.448 | 17.536.299 |
| Thời gian trung vị mỗi task, giây | 70,7 | 84,7 | 87,2 | 88,3 |
| USD API theo trace đã chấm, chưa tính GPU | 0,1936 | 0,3447 | 0,3835 | 0,4327 |

Token phía phục vụ cộng cả input và output của các model khác nhau theo usage. Không gồm caller và evaluator. Số token giảm 10,37% trên tổng và giảm ở 46/54 cặp. Riêng token Qwen giảm 46,05%. Token không quy đổi trực tiếp thành chi phí hoặc FLOP. Thời gian có cả độ trễ mạng, khởi động và retry. V3.1 dùng Mammoth cùng miền chuyên gia tương tự và đã đạt ít lỗi tool hơn Core với tổng token thấp hơn. Chưa tách được tác động của tool masking, model điều phối và review.

### So sánh ghép cặp với Single

- 33 cùng đạt, 10 cùng trượt, Core thắng 4 và thua 7. Chênh lệch −5,56 điểm phần trăm. McNemar chính xác hai phía p = 0,5488. Không đủ bằng chứng tăng accuracy hoặc kết luận tương đương.
- Cả bốn thắng lợi đều không gọi Reviewer. Airline 005 và 006 loại bỏ 10 lệnh sai miền mỗi task. Telecom 043 tránh hai lệnh không tồn tại và đạt kiểm tra MMS. Retail 003 tránh lỗi truyền item_id vào get_product_details. Hai hội thoại khác nhau nên chưa thể quy toàn bộ chênh lệch cho các lỗi này.
- Bảy ca thua là Telecom 018, 021, 037, 046, Airline 010, 041 và Retail 092. Core thua V3.1 theo cặp 3 thắng, 9 thua và thua V3.2 với 5 thắng, 8 thua.
- Tỷ lệ lỗi trên phản hồi tool phía agent giảm từ 61/426 (14,32%) xuống 18/452 (3,98%). Trên đơn vị task, 14 hết lỗi, 3 có lỗi mới, 6 cùng có lỗi. McNemar chính xác p = 0,0127 cho chỉ số phụ này. Nếu trừ số lần gọi sai miền thì còn 28 so với 12 lỗi. Đếm theo task tránh coi hàng trăm lệnh trong cùng hội thoại là độc lập.
- Có 13 task dùng Reviewer. Bốn cùng đạt, năm cùng trượt và bốn Core thua Single. Đây là nhóm được chọn theo độ khó và hành vi hệ thống. Không thể kết luận review gây ra bốn thất bại.

## Điều đã xảy ra tại checkpoint

[252 bản nháp](../reports/tau2/drafts.csv) · [Phản hồi và lượt sửa](../reports/tau2/repair_audit.json)

- JEV có 1.033 lựa chọn điều phối, gồm 40 STOP, và 252 lần sàng lọc. Có 57 tổ hợp task, tên tool và đối số khác nhau. Đếm này bỏ qua thay đổi ngữ cảnh. Không tương đương 57 quyết định độc lập.
- 41 PASS và 211 ESCALATE. Có 210 lần LLM đã trả lời, gồm 10 ACCEPT và 200 REVISE. Một ESCALATE chưa có review khi hết bước. Một REVISE khác chưa được xử lý khi hết bước.
- 51 lần thực thi, 139 trả expert sửa, 60 hủy sau giới hạn cục bộ và 2 còn chờ. Đã kiểm tra ID dispatch của các draft thực thi và xác nhận các draft bị bác không vào môi trường dưới ID đó. Trong 51 ghi, 4 bị tool từ chối, gồm hai PASS và hai ACCEPT.
- Trong 139 lượt trả expert sửa, 126 lặp lại chính xác lệnh và đối số cũ (90,65%), 13 chuyển sang hành động khác không phải ghi. Không có lượt nào ngay lập tức sinh lệnh ghi khác. Sau khi hỏi hoặc đọc thêm, một số lượt sau mới thay đổi. 193/200 REVISE tập trung ở sáu task. Sau khi hủy, router có thể chọn lại expert với lịch sử công khai chưa đổi. Giới hạn hai lần sửa cục bộ không giới hạn việc mở lại cùng bản nháp.
- Bốn task max_steps chiếm 6.214.715 token phía phục vụ và 0,1623 USD API. Airline 010 gọi tìm chuyến bay thẳng 65 lần, không gọi Reviewer. Retail 038 có 46 REVISE, Telecom 021 có 52 và Telecom 037 có 26. Riêng ba task này chiếm 124/200 REVISE.

### Đọc trace

| Task | Bằng chứng |
|---|---|
| Airline 012 | Reviewer nêu đúng reservation_id bị thiếu. Đề xuất đầu tiên không vào môi trường. Lệnh cuối có ID và task đạt, nhưng mất 33 REVISE. Single cũng đạt. |
| Airline 041 | Reviewer phát hiện thiếu một người. Sau khi hỏi lại, lệnh đã có hai người và tool chấp nhận. Đảo thứ tự so với tham chiếu khiến DB trượt. Trên bản sao, đảo lại thứ tự trong lệnh và kết quả trả về tương ứng làm DB match chuyển từ false sang true. Giữ nguyên điểm 0. [Kiểm tra ENV](../reports/tau2/order_check.json). |
| Airline 021 | Reviewer phát hiện thiếu thanh toán nhưng sau đó chấp nhận số tiền sai và một lệnh thiếu đối số. Caller nhắc phải trả 5 USD thay vì 55 USD. Single và Core cùng đạt. |
| Telecom 035 | Sau nhiều phản đối và hỏi lại, khách tiết lộ đang ở Pháp. Core bật roaming, khách kiểm tra được MMS. Single chuyển người thật. Cả hai đạt. Trong 10 task có kiểm tra MMS ở cả hai hệ thống, mỗi bên có 8 kết quả kiểm tra cuối thành công. |
| Telecom 021 | Reviewer yêu cầu kiểm tra thanh toán trước khi phục hồi đường dây. Expert lặp lại lệnh resume_line thay vì lấy bằng chứng mới. Task hết bước dù không gặp lỗi tool nào. |
| Retail 092 | Reviewer đã xem thao tác đổi hàng. Sau đó hai lệnh trả hàng tách riêng đều qua JEV, lệnh đầu làm đơn chuyển trạng thái và lệnh sau trượt. Screening từng lệnh bỏ sót ràng buộc phải gộp món. |

## Phép kiểm tra bổ sung trên 55 bản nháp V3.2

Phát lại bằng chứng công khai trước khi ghi, cùng policy và tham số. Cho cả JEV và Reviewer đánh giá độc lập từng bản, kể cả khi JEV chọn PASS. Không gọi Qwen hoặc thực thi lệnh. Đã xác minh input với trace gốc. [55 kết quả](../reports/tau2/probe55.csv).

| Kết quả tool gốc | PASS + ACCEPT | PASS + REVISE | ESCALATE + ACCEPT | ESCALATE + REVISE |
|---|---:|---:|---:|---:|
| Có lỗi | 0 | 1 | 0 | 2 |
| Không báo lỗi | 38 | 1 | 6 | 7 |

JEV chuyển 15/55, bắt được 2/3 lỗi tool. LLM yêu cầu sửa cả ba khi xem độc lập. Airline 041 bị JEV bỏ qua. Với Airline 021, LLM phản đối nhưng dùng tổng 112 USD khác tổng 297 USD từ tool ở trajectory V3.2. Không đánh đồng việc phản đối với chẩn đoán đúng. 52 lệnh không báo lỗi chưa được gán nhãn đúng nghiệp vụ, do đó không tính precision từ nhóm này. Tỷ lệ chuyển review 15/55 thấp hơn 211/252 trên Core vì lịch sử, loại hành động và số lần lặp khác nhau.

## Chi phí và xử lý lỗi

| Hạng mục OpenRouter | USD |
|---|---:|
| Router JEV | 0,13767 |
| Screener JEV | 0,08675 |
| LLM Reviewer | 0,10163 |
| Caller | 0,03541 |
| Evaluator native | 0,07121 |
| Tổng 54 trace đã chấm | 0,43268 |
| Kiểm tra riêng 55 bản nháp lịch sử | 0,04042 |
| Chênh lệch còn lại, bao gồm lượt gián đoạn và độ trễ ghi nhận | 0,03771 |


API trace Core cao gấp khoảng 2,23 lần Single. Không đủ dữ liệu để tính chênh lệch GPU trên từng task với baseline.

Runner ghi 75 sự kiện retry HTTP 429. Hai episode Telecom 016 và 019 hết retry trước khi có điểm, chạy lại tuần tự cùng cấu hình. Giữ cả trace lỗi. Retail 003 trả HTTP 402 ở giai đoạn chấm. Đã dùng lại trajectory, kiểm tra hash không đổi, đặt giới hạn phản hồi NL assertions là 4.096 token, giữ nguyên model, prompt và thang điểm. Đây là một khác biệt kỹ thuật với lần chấm Single. Không chạy lại task nào đã có điểm. Không có pending episode. Bảy kiểm thử offline đạt.

Không phân bổ được chi phí GPU cho từng task từ trace.

## Khuyến nghị

Giữ Single và V3.1 làm mốc. Chưa chạy Extended hoặc tập lớn. Trước khi chi thêm, kiểm thử bằng các trạng thái đã lưu xem expert có thay đổi đối số, hỏi lại hoặc đọc thêm sau REVISE hay không. Một thử nghiệm tiếp theo có thể đưa lý do đã bị bác và kết quả lần sửa gần nhất vào cả expert lẫn router khi mở lại cùng đề xuất, giữ quyền quyết định của router. Chỉ so sánh tác dụng review bằng cấu hình đối chứng cùng JEV, cùng expert, cùng policy, tắt riêng screening và review. Không thay đổi điểm của pilot này.
