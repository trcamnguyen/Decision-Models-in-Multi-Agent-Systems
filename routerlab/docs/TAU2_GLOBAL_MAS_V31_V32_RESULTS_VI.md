# τ²-Bench Global Dual · Đánh giá V3.1 và V3.2 trên Pilot54

> Bản lưu theo giai đoạn. Các đường dẫn trace nội bộ đã lược bỏ. Xem [báo cáo tổng hợp](TAU2_DEVELOPMENT_REPORT_VI.md) và [hướng dẫn bản công khai](TAU2_REPRODUCTION_VI.md).

Ngày 18/12/2026. **Chốt chưa mở rộng Global MAS lên tập lớn để chứng minh lợi ích cộng tác.** V3.1 là ứng viên gọn nhất trong hai nhánh Mammoth. Nó đạt 43/54 so với 40/54 của Single nhưng chỉ dùng một Executor trong từng task. V3.2 đạt 40/54. Cả hai lượt Reviewer đều không dẫn đến thay đổi trước khi ghi.

## Thiết kế và phạm vi

Đã chạy V3.1 trước rồi mới triển khai và chạy V3.2. Cả hai dùng đúng 54 ID đã khóa, một trial mỗi ID, seed 42, tiếng Anh, chế độ Dual. Không chạy lại Single, V1, V2 hoặc V3. Cùng Qwen3.5-2B trên Modal, caller DeepSeek V4.1 Flash 1214 qua Together, evaluator native và giới hạn 150 bước. Giữ 10 lỗi và 900 giây. Cùng seed vẫn có thể sinh các hội thoại khác nhau.

- **V3.1** thay JEV bằng baseten/mammoth-1 và thay đầu vào router. Giữ lời khách, các tool call và kết quả công khai, lời assistant trong 10 sự kiện gần nhất, số bước native còn lại. Chỉ thu gọn kết quả tool lớn khi vượt ngưỡng 34.000 ký tự. Không có lần thu gọn nào của hàm này trong hai pilot. Không đưa policy vào router, không đưa dữ liệu riêng của thiết bị khách hay mục tiêu ẩn vào bất kỳ vai nào. Router chỉ thấy metadata của ghi chú, không nhận nội dung. Chênh lệch V3.1–V3 bao gồm cả router và cách biểu diễn thông tin.
- **V3.2** giữ đường xử lý V3.1, thêm trạng thái chờ cho 19 công cụ có thể thay đổi dữ liệu nghiệp vụ. Tra cứu và chuyển người thật giữ đường đi trực tiếp. Một bản nháp chiếm một bước. Khi có bản nháp, Mammoth được chọn EXECUTE, bất kỳ vai nào trong 9 vai hoặc STOP. Reviewer thấy tên tool và tham số dự kiến. Executor được chọn lại có thể thay thế đề xuất. Không ép review hay ép chuyển vai. Ghi chú của specialist chỉ đến Executor. Vì vậy quyết định EXECUTE ngay sau review vẫn dựa vào trạng thái của ghi chú và dữ liệu công khai.
- **Đối chứng** giữ nguyên điểm native kể cả khi trải nghiệm khách không tốt. Kiểm tra hash mã nguồn, ID, phiên bản dữ liệu, evaluator, provider, thứ tự, trace và kết quả gốc. Đã chạy hai kiểm thử V3.1 và năm kiểm thử V3.2, gồm dừng, thực thi, thay bản nháp, quyền riêng tư và kiểm tra cấu hình. Tổng cộng 108 kết quả mới, không thiếu task.

## So sánh cùng 54 ID

| Phương pháp | Airline | Retail | Telecom | Tổng | Tỷ lệ | Thắng / thua Single |
|---|---:|---:|---:|---:|---:|---:|
| [Single Dual](../reports/tau2/single.md) | 8/15 | 9/15 | 23/24 | 40 | 74,07% | — |
| [V1](../reports/tau2/v1.md) | 11/15 | 11/15 | 17/24 | 39 | 72,22% | 9 / 10 |
| [V2 Shared](../reports/tau2/v2.md) | 8/15 | 7/15 | 19/24 | 34 | 62,96% | 5 / 11 |
| [V3](../reports/tau2/v3.md) | 10/15 | 10/15 | 21/24 | 41 | 75,93% | 6 / 5 |
| V3.1 | 10/15 | 9/15 | 24/24 | **43** | **79,63%** | 6 / 3 |
| V3.2 | 9/15 | 8/15 | 23/24 | 40 | 74,07% | 6 / 6 |

V3.1 hơn Single 5,56 điểm phần trăm. Có 37 cặp cùng đạt, 8 cặp cùng trượt, 9 cặp bất đồng. McNemar chính xác hai phía p = 0,508. V3.2 so với Single có 34 cặp cùng đạt, 8 cùng trượt, p = 1. V3.2 thắng V3.1 ở 2 ca và thua ở 5 ca, p = 0,453. V3.1 thắng V3 ở 5 ca và thua 3, p = 0,727. Các kiểm định mang tính thăm dò, chưa điều chỉnh nhiều so sánh. Pilot đã dùng nhiều lần để phát triển phương pháp. Không suy ra tương đương hoặc ưu thế tổng quát.

**Ba task cả năm cấu hình MAS đều thắng Single** là Airline 005, Airline 006 và Telecom 043. Single gọi sai miền 10 lần trên mỗi task Airline này và dừng vì quá nhiều lỗi. Ở Telecom 043, Single gọi hai công cụ không hợp lệ và bỏ sót cấp quyền storage. Các bản MAS đều tránh được lỗi tool ở Telecom 043. Ba ca này giải thích toàn bộ chênh lệch ròng V3.1 với Single. Trên 51 ca còn lại V3.1 và Single cùng đạt 40, có ba thắng và ba thua. Đây là phân tích sau khi xem kết quả.

- V3.1 còn thắng Airline 013, Retail 003 và Retail 094. Thua Airline 021, Retail 011 và Retail 035.
- V3.2 so với V3.1 thắng Retail 011 và 068. Thua Airline 013, Retail 044, 092, 107 và Telecom 050. Cả bảy task đổi điểm đều không có Reviewer hoặc Analyst. Chưa thể quy chênh lệch cho việc thêm bước kiểm tra.
- Cả hai nhánh đều không đổi miền Executor giữa chừng trong bất kỳ task nào. V3.1 có 9 lượt chọn sai miền trong Airline 001 và 024, V3.2 có 11 lượt sai trong Airline 024. Không nên dùng riêng số tool call sai miền để suy ra chất lượng router.

## Cộng tác qua trace và raw output

V3.1 có 913 quyết định gồm 878 Executor và 35 STOP. V3.2 có 997 quyết định gồm 908 Executor, 55 EXECUTE, 2 Reviewer, 0 Analyst và 32 STOP. Trong 36 task có 55 bản nháp, 53 bản được thực thi trực tiếp, hai bản có review. Đối chiếu raw output với dispatch xác nhận cả 55 được gửi nguyên trạng. Không bản nào được trả lại hoặc hủy. Hai ghi chú hợp lệ được chuyển cho 8 lượt Executor về sau, không lượt nào nhận trước khi chính bản nháp được thực thi.

| Trace | Quan sát và cách diễn giải |
|---|---|
| Airline 041 | Đề xuất cập nhật chỉ có một trong hai hành khách. Reviewer nhắc quy tắc giữ nguyên số người nhưng không chỉ rõ cách sửa danh sách. Router thực thi nguyên bản, tool báo sai số người. Executor nhận note sau đó và gửi đủ hai người. Single, V3 và V3.1 đều tự sửa theo cùng trình tự một rồi hai người. |
| Airline 021 | Reviewer nói dùng hai certificate, trong khi bản nháp dùng một certificate 250 USD và thẻ 112 USD. Lỗi thật là tổng 362 USD thay vì 297 USD. Tool từ chối, sau đó giá được sửa. Hội thoại đã chuyển sang LGA, trong khi evaluator yêu cầu hành trình từ JFK. Không nên dùng một cờ phản đối tự do của SLM để chặn giao dịch. |
| Retail 011 | Mammoth chọn EXECUTE. Tool từ chối đổi phương thức hoàn tiền. Executor nhận ra policy và chuyển người thật, giữ database đúng. V3.1 ghi nhầm về phương thức gốc và trượt. |
| Retail 068 | Không hề có bản nháp ghi. Khách xác nhận mã đơn và nhắc lại 829,43 USD cho Executor. V3.1 chuyển người thật. Đây là ví dụ về biến thiên hội thoại. |
| Retail 035 | Cả hai caller đưa địa chỉ khác địa chỉ tham chiếu. Executor áp dụng địa chỉ khách vừa xác nhận nên database trượt. Giữ nguyên điểm. |
| Telecom 050 | Khách báo MMS vẫn lỗi sau nạp dữ liệu. Sau khi khách xác nhận 5G tốt, Mammoth STOP dù lời báo lỗi vẫn có trong state. Chỉ báo kết nối không xác nhận gửi MMS thành công. |
| Airline 001 | V3.1 chọn nhầm Retail cả năm lượt, nhưng vẫn đạt nhờ database khớp và không có thông tin bắt buộc phải truyền đạt. Điểm chính thức không bao phủ mọi sai sót hội thoại. |

## Tài nguyên

| Cấu hình | Lượt Qwen | Token Qwen | Token router | Lỗi tool | Gọi sai miền | USD API trong trace |
|---|---:|---:|---:|---:|---:|---:|
| Single | 975 | 19.564.994 | 0 | 61 | 33 | 0,1936 |
| V1 | 907 | 7.358.959 | 1.976.994 | 32 | 0 | 0,1580 |
| V2 Shared | 923 | 8.427.528 | 2.187.313 | 39 | 0 | 0,1555 |
| V3 | 1.077 | 9.292.272 | 2.428.831 | 14 | 0 | 0,1765 |
| V3.1 | 878 | 7.661.469 | 2.466.222 | 14 | 1 | 0,3447 |
| V3.2 | 910 | 7.968.516 | 2.824.932 | 20 | 5 | 0,3835 |

V3.1 giảm 60,8% token Qwen và 77,0% số lỗi tool so với Single. Riêng hai ca Airline 005/006 đã chiếm 20 lỗi của Single. Số task gặp lỗi tool giảm từ 20 xuống 11. Đếm lỗi trên mọi message tool, kể cả phía khách. Cột sai miền chỉ tính lệnh đã dispatch. USD API gồm caller, judge và router, chưa tính GPU. Mỗi cấu hình có phân bố token và độ trễ khác nhau, chưa thể suy ra chi phí toàn hệ thống giảm.

Tổng theo trace 0,72813 USD. Ghi nhận 81 và 34 lượt RateLimitError của caller đã được xử lý tại mức request. Không đổi provider và không chạy lại task có điểm. Các quyết định lúc có bản nháp tốn riêng 0,02580 USD. Giữ cấu hình Modal tự tắt sau 300 giây.

Theo từng cặp, cả V3.1 và V3.2 đều dùng ít token Qwen hơn Single trên **54/54 task**. Trung vị giảm lần lượt 173.772 và 180.403,5 token mỗi task. V3.1 giảm lỗi tool trên 16 task, không đổi trên 33 và tăng lỗi trên 5. V3.2 giảm lỗi trên 15 task, không đổi trên 36 và tăng trên 3. Tiết kiệm token là kết quả nhất quán nhất. Điều này phù hợp với việc không nạp đồng thời policy và bộ công cụ của cả ba miền vào Qwen ở mỗi lượt.

Sau khi chấm xong, chạy chung cả 11 kiểm thử offline của V3, V3.1 và V3.2, tất cả đều đạt. Kiểm tra lại 54 ID trong từng nhánh cùng các hash tham chiếu. Các mã trong cấu hình dùng tên bộ chuyển đổi giao thức jev, checkpoint thực tế trong cả 1.910 quyết định mới là baseten/mammoth-1-20261021.

Chi phí GPU cho hai pilot chưa được phân tách theo cấu hình.

## Quyết định thiết kế

| Quyết định | Kết luận từ các phiên bản |
|---|---|
| Pool chung ba miền, tách policy và công cụ theo miền | **Giữ.** Giảm độ dài context, nhầm miền và lỗi tool. Đây là lợi ích rõ nhất. Chưa tách được hiệu ứng của prompt và chọn miền. |
| Một Executor đủ quyền trong miền | **Giữ.** V3.1 không cần đổi Executor. V1 phân mảnh thành 12 vai, đạt tốt ở Airline/Retail nhưng mất 7 ca Telecom so với Single và chỉ cứu một. Không chứng minh được cần chia nhỏ quyền. |
| Lịch sử công khai, phân biệt lời nói với hành động, kết quả tool và ngân sách | **Giữ.** Chi phí có thể đo được, tín hiệu kiểm chứng được, không lộ trạng thái riêng của khách. V3.1 đổi cả model nên chưa tách riêng được lợi ích mở rộng state. |
| Chia sẻ trực tiếp kết quả giữa các vai | **Giữ nếu có nhiều vai.** Trên 12 ca đối chứng V2, Shared có 15 lượt tra cứu lặp, Local 74, Union 8. Điểm là 7, 8 và 8. Có lợi về tránh đọc lặp so với Local, chưa xác nhận tăng điểm. |
| Sổ bằng chứng V2 dựa vào từ khóa và giữ specialist qua nhiều bước | **Bỏ khỏi cấu hình chính.** Sao chép thêm dữ liệu, chưa chứng minh lợi ích về điểm. Cơ chế giữ vai làm mất quyền chọn lại từng bước mà nghiên cứu yêu cầu. Không quy toàn bộ suy giảm V2 cho riêng cơ chế này. |
| Router tự quyết định STOP và agent mỗi bước | **Giữ quyền tự quyết theo mục tiêu nghiên cứu.** Theo dõi riêng dừng trước khi xác minh mục tiêu. V3.1 chọn STOP 35 lần, 31 đạt. V3.2 chọn 32 lần, 27 đạt. Chưa biết có cần gọi router mọi bước thay vì chỉ phân miền ban đầu. |
| Analyst, Reviewer tự do và ghi chú có tham chiếu | **Chỉ giữ ở nhánh nghiên cứu.** V3 lặp phân tích, V3.1 không dùng, V3.2 có hai ghi chú không can thiệp được trước ghi. Trích dẫn hợp lệ không đảm bảo nội dung đúng. |
| Kiểm tra trước khi ghi theo V3.2 | **Không mở rộng.** Tốn thêm quyết định, chưa thay đổi một lần thực thi nào. Tách router khỏi lời chỉ đạo của SLM là hợp lý, nhưng chỉ có metadata khiến router không biết Reviewer đồng ý hay phản đối. |
| Đổi backbone, thêm vai phục hồi hoặc quy tắc riêng theo task | **Chưa có căn cứ để thêm.** Các thí nghiệm Global không cô lập tác động của các lựa chọn này. Telecom 9B riêng có Single 50/50 và JEV 46/50, khác cấu hình nên không gộp điểm. |

## Chốt hướng nghiên cứu

Đóng băng Single và lưu V3.1 như đối chứng định tuyến theo miền. Chưa chi cho tập lớn với tư cách thí nghiệm xác nhận lợi ích phối hợp đa tác tử. Nếu tiếp tục τ², đối chứng quan trọng nhất là cùng Mammoth chọn miền một lần rồi giữ một Executor có cùng policy, công cụ, model và ngân sách. Nếu cần cô lập quyền đổi vai, có thể giữ lựa chọn CONTINUE/STOP sau bước đầu trong đối chứng. Trước khi mở rộng cần thấy specialist thực sự sửa được đề xuất sai trước hành động trên nhiều task, kiểm tra số sửa đúng và số làm hỏng, rồi so sánh ghép cặp trên task chưa dùng để thiết kế. Đây là đề xuất, chưa chạy thêm.

[Runner V3.1](../scripts/run_tau2_global_v31.py) · [Runner V3.2](../scripts/run_tau2_global_v32.py) · [Agent V3.1](../src/routerlab/tau2_dynamic_v31.py) · [Agent V3.2](../src/routerlab/tau2_dynamic_v32.py) · [Kiểm tra V3.1](../scripts/audit_tau2_mammoth.py) · [Kiểm tra V3.2](../scripts/audit_tau2_v32.py) · [Bảng 54 cặp, cả sáu cấu hình](../reports/tau2/pilot54.csv) · 55 bản nháp · Hai ghi chú
