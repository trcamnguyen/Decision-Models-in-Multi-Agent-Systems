# τ²-Bench · Kiểm chứng reviewer SLM và thử nghiệm V4

> **Trạng thái lưu trữ** · Tạm dừng phát triển V4. Những đề xuất cuối báo cáo chỉ là giả thuyết chưa triển khai. Các so sánh decision model tiếp theo dùng [Jev-LiteMAS](TAU2_DECISION_MODELS_VI.md).

**Đã thử V4 và dừng ở Pilot54.** V4 đạt 39/54 so với Single 40/54 và V3.1 43/54. Cả sáu task thắng Single đều không gọi reviewer. Ba task chiếm 82/98 lượt review. Trước khi thay backbone, cần giải quyết việc đưa cùng một lệnh trở lại cùng trạng thái và mâu thuẫn giữa quyết định trả sửa với nhận xét chấp thuận.

## Cách đọc kết quả

Có hai đơn vị quan sát. Phép phát lại dùng bản nháp trước khi gọi công cụ. Pilot native dùng điểm nhị phân cuối hội thoại. Yêu cầu sửa một lệnh, chẩn đoán đúng, executor sửa đúng và hoàn thành task là bốn kết quả khác nhau.

[Tiêu chí chọn trước](TAU2_V4_PROBE_PLAN_VI.md) dùng ba lỗi có phản hồi tool và sáu đối chứng thủ công. Thiết kế ban đầu không qua tiêu chí. Sau khi xem dữ liệu, chúng tôi thử biến thể dùng bộ sàng lọc nhị phân đã lưu của Jev-LiteMAS. Biến thể này đủ điều kiện thăm dò. Cả quyết định chọn thiết kế và đánh giá native đều sử dụng Pilot54 nên có thiên lệch lựa chọn. Đây là dữ liệu phát triển, một trial mỗi task, seed 42. Không dùng thêm Global200.

## 1. Reviewer có nhận ra lỗi trước khi thực thi không?

[55 bản nháp trên 36 task V3.2](TAU2_V4_PROBE55.csv) có cùng trạng thái công khai, policy và lệnh đề xuất. Không cho model thấy nhãn hay phản hồi tương lai. Hai Qwen3.5 chạy BF16, tắt thinking, giới hạn 512 token với cùng prompt và schema. DeepSeek lấy từ lần phát lại đã lưu, khác prompt và chỉ có hai nhãn.

| Reviewer | Đề nghị sửa /55 | Chấp nhận | Chưa rõ | Đề nghị sửa trên 3 lỗi | Chẩn đoán đúng nguyên nhân lỗi tool | Đề nghị sửa trên 6 đối chứng |
|---|---:|---:|---:|---:|---:|---:|
| 2B | 47 | 2 | 6 | 3 | 0 | 5 |
| 4B | 34 | 19 | 2 | 2 | 1 | 2 |
| 4B nêu bằng chứng trước | 20 | 32 | 3 | 0 | 0 | 2 |
| DeepSeek tham chiếu | 11 | 44 | 0 | 3 | 2 | 0 |

Các phản hồi chưa rõ trong ba cấu hình SLM đều chạm giới hạn sinh. Bản nêu bằng chứng trước thay cả prompt và thứ tự trường. Cả 52 phản hồi hoàn chỉnh của biến thể này đều có mã trích dẫn không hợp lệ theo schema kiểm tra của harness. Vì vậy không thể quy kết kết quả riêng cho thứ tự trường. Hai bản chuẩn có lần lượt 48 và 47 phản hồi qua kiểm tra mã, kể cả danh sách rỗng. Mã hợp lệ chỉ cho biết sự kiện tồn tại.

- **Airline 041, lượt 7**. Lệnh cập nhật thiếu một hành khách. 2B đòi xác nhận, 4B cho qua. DeepSeek nhận ra lỗi thiếu người. Khi ép executor xem lại với nhận xét của từng SLM, cả hai lần đều lặp lệnh cũ.
- **Airline 021, lượt 19**. Tool yêu cầu 297 USD, lệnh trả 362 USD. 2B yêu cầu xác nhận. 4B và DeepSeek có nghi vấn về thanh toán nhưng cùng dựa vào 112 USD. Sau nhận xét 4B, executor vẫn dùng con số sai này. DeepSeek còn chỉ ra vấn đề riêng ở ngày bay.
- **Retail 011, lượt 9**. 2B muốn xác nhận lại phương thức PayPal không hợp lệ. Với 4B, executor nêu đúng ràng buộc thẻ gốc hoặc thẻ quà tặng rồi hỏi lại khách. Đây là một bước sửa đúng khi phát lại, chưa đo được kết quả cuối hội thoại từ bước đó.

Không coi 52 lần tool chấp nhận là nhãn đúng nghiệp vụ. Sáu đối chứng được chọn thủ công nên tỷ lệ phản đối trên đó chỉ mang tính mô tả.

## 2. Router có đưa đúng lệnh đến reviewer không?

| Quyết định trước hành động | Chuyển review | Trả về sửa sau toàn bộ quyết định | Lệnh lỗi bị giữ | Đối chứng bị giữ |
|---|---:|---:|---:|---:|
| V3.2 Mammoth đã chạy | 2 | 0 | 0/3 | 0/6 |
| JEV có EXECUTE, REVIEW, REVISE, STOP | 0 | 17 | 2/3 | 1/6 |
| JEV bỏ REVISE trực tiếp, có STOP, sau đó dùng 4B và JEV | 10 | 9 | 1/3 | 0/6 |
| JEV PASS hoặc ESCALATE, sau đó dùng 4B và JEV | 15 | 12 | 2/3 | 0/6 |

Khi JEV tự trả sửa, executor chỉ nhận lời nhắc kiểm tra chung. Nó lặp nguyên 14/17 lệnh, bao gồm cả hai lệnh lỗi bị trả. Ba lượt khác chuyển sang văn bản. Bỏ REVISE trực tiếp giúp gọi reviewer nhưng chỉ chọn đúng một lệnh lỗi. Với bộ sàng lọc nhị phân, 40 lệnh được thông qua, 15 lệnh được xem xét, ba lệnh trong số này được JEV chấp nhận và 12 bị trả. Trong 12 lệnh có 10 lệnh mà tool từng chấp nhận. Không có đủ nhãn để kết luận cả 10 đều bị trả oan.

Khi giả định cả 55 lệnh đều qua review, so với chỉ báo đã nhận review, tín hiệu 2B đổi 16 quyết định và 4B đổi 15 quyết định. Số lỗi bị giữ tương ứng là 1 và 2, trong khi chỉ báo cũng giữ 2. Trên riêng 15 lệnh qua bộ sàng lọc, JEV đồng ý với 4B cả 15 lần. So với chỉ báo, JEV đổi bốn quyết định, đều trên các lệnh tool từng chấp nhận. Trong đó Airline 021 lượt 24 đã sửa thành 250 + 47 = 297 USD, nhưng 4B nhầm lẫn với lần thất bại trước và JEV trả về sửa. Sáu đối chứng ban đầu không bao gồm lượt này.

Biến thể nhị phân ghép các quyết định đã lưu trên đúng cùng trạng thái, chỉ tính kết quả sau review nếu thực sự qua ESCALATE. Đây là phát lại một bước. Khi chọn biến thể, không dùng kết quả ép review trên các lệnh PASS để tính đạt.

## 3. Thiết kế chạy native

- JEV chọn một trong ba executor theo domain hoặc STOP. Cùng Qwen3.5-2B cho ba executor, user simulator DeepSeek Flash qua Together. Cùng bộ đánh giá native và manifest với Single.
- Chỉ giữ riêng lệnh ghi. JEV chọn PASS để thực thi hoặc ESCALATE để chuyển Qwen3.5-4B. Không có STOP trong riêng bước sàng lọc nhị phân.
- Sau review, JEV nhận trạng thái, policy, lệnh và ba trường verdict, issue, evidence. JEV chọn EXECUTE, REVISE hoặc STOP. Executor nhận nhận xét chi tiết khi cần sửa và được yêu cầu giải quyết điều kiện đầu tiên còn thiếu. Sau tối đa hai lần sửa liên tiếp, rút bản nháp và trả quyền chọn vai trò cho JEV.
- Cơ chế trả sửa có chỉ định lại tác giả. Đây là giới hạn của phép thử nếu mục tiêu là để router tự chọn mọi bước. V4 thử một biến thể của Jev-LiteMAS với reviewer SLM và quyết định cuối của router. Nó khác V3.2 cả router, cách sàng lọc, reviewer và lời nhắc sửa lỗi.

## 4. Kết quả native trên cùng 54 task

[Điểm từng task](TAU2_V4_MATCHED54.csv) · [Nhật ký quyết định cho 142 bản nháp](TAU2_V4_DRAFTS.csv)

| Hệ | Airline /15 | Retail /15 | Telecom /24 | Đạt /54 | Đạt không lỗi tool | Lỗi tool | Lượt tool | Triệu token phục vụ | API USD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Single | 8 | 9 | 23 | 40 | 29 | 61 | 426 | 19,56 | 0,194 |
| V1 | 11 | 11 | 17 | 39 | 33 | 32 | 392 | 9,34 | 0,158 |
| V3 | 10 | 10 | 21 | 41 | 36 | 14 | 394 | 11,72 | 0,176 |
| V3.1 | 10 | 9 | 24 | 43 | 36 | 14 | 393 | 10,13 | 0,345 |
| V3.2 | 9 | 8 | 23 | 40 | 31 | 20 | 404 | 10,79 | 0,383 |
| Jev-LiteMAS Core ban đầu | 8 | 9 | 20 | 37 | 33 | 18 | 452 | 17,54 | 0,433 |
| V4 | 10 | 8 | 21 | 39 | 33 | 24 | 473 | 16,33 | 0,328 |

Chỉ V4 chạy mới. Tất cả dòng so khớp mã task gốc và seed. Điểm không lỗi tool yêu cầu reward 1 và không có lỗi tool phía assistant. Token phục vụ cộng executor, router và reviewer, gồm cả bản nháp bị rút. Chi phí API cộng cả user và judge theo trace, chưa gồm GPU Modal và các lần gọi hạ tầng không được lưu trong trajectory. Khác biệt chi phí chấm điểm ảnh hưởng đến tổng. Không suy ra tốc độ từ token khi khác cấu hình, mức chạy song song và thời gian chờ dịch vụ.

- V4 đạt 72,2%, Single 74,1%. V4 thắng 6, thua 7, hòa 41. McNemar chính xác hai phía p = 1,00. So với V3.1, V4 thắng 2, thua 6, hòa 46, p = 0,289. Đây là số mô tả sau chọn thiết kế, không đủ kết luận tương đương hay vượt trội.
- So với Single, V4 có thêm 4 task đạt sạch lỗi tool và giảm 37 lỗi. Trong đó số lỗi sai domain giảm từ 33 xuống 4. V4 tăng 47 lượt tool, dùng 1.071 lượt executor so với 975, chưa tính model điều phối và reviewer. V1 đã đạt 33 task sạch lỗi. V3 và V3.1 đều đạt 36 với 14 lỗi.
- [13 task từng dùng để sửa feedback](TAU2_JEV_ACTION_MATCHED.csv) cho kết quả 8/13 với V4, 6 lỗi và 50 review. Bản Jev-LiteMAS cải tiến với reviewer DeepSeek đạt 8/13 cả hai lần, lần lượt 7 và 4 lỗi, 32 và 20 review. Đây là tập con đã chọn từ Core cũ. Không lấy 37/54 của Core cũ để đại diện cho phiên bản cải tiến.

### Review có giải thêm task không?

Trên 11 task có review, V4 đạt 6 và Single đạt 9. V4 thắng 0, thua 3, hòa 8. Trên 43 task còn lại, V4 thắng 6, thua 4 và hòa 33. Các task có review có thể khó hơn ngay từ đầu. Chênh lệch giữa hai nhóm không ước lượng tác động nhân quả của review. Điều có thể kết luận trực tiếp là cả sáu chiến thắng đều xảy ra khi reviewer không tham gia.

Sáu ca thắng gồm Airline 005, 006, 013, 040, Retail 003 và Telecom 043. Single gọi nhầm công cụ ở Airline 005 và 006 rồi chạm ngưỡng lỗi. V4 dùng đúng nhóm công cụ. Telecom 043 kiểm tra được MMS sau khi cấp quyền, còn Single chuyển người thật. Bằng chứng này phù hợp với lợi ích của phân miền và diễn tiến hội thoại. Chưa tách được tác động riêng của router khỏi tool mask.

### Điều gì xảy ra trước lệnh ghi?

JEV cho 43 lệnh đi thẳng, chuyển 99 lệnh sang review. Có 98 phản hồi hoàn chỉnh. Trong 83 lần 4B yêu cầu sửa, JEV đều đồng ý. Trong 15 lần 4B chấp nhận, JEV cho chạy 4 và trả sửa 11. Có 47 bản nháp thực thi, 68 lần trả trực tiếp, 25 lần rút và 2 bản còn treo khi hết thời gian. Hai bản còn treo gồm một bản chưa nhận review, một bản đã có quyết định sửa. Mã lệnh và đối số của 47 bản thực thi khớp lịch sử công khai. Mã của các bản còn lại không xuất hiện trong danh sách thực thi.

Sau 93 lần trả hoặc rút có lượt kế tiếp cùng tác giả, executor lặp ngay 73 lần, chuyển sang văn bản 12, đọc 5, đổi lệnh ghi 3. Có 72/98 review lặp một đề xuất đã thấy tại cùng vị trí lịch sử trong cùng task. Các tỷ lệ này bị chi phối bởi ba task. Riêng ba task đó chiếm 82/98 lượt review, gần 3,79 triệu token phục vụ và 0,074 USD API.

**Lần đầu và các lần lặp khác nhau rõ rệt.** Khi chỉ xét lần đầu mỗi tổ hợp task, vị trí trong lịch sử, tác giả và lệnh kèm đối số, có 22 lần trả sửa quan sát được lượt kế tiếp. Executor lặp 4, chuyển sang văn bản 12, đọc 5, đổi lệnh ghi 1. Với các lần trả sửa đã lặp lại cùng đề xuất tại cùng vị trí lịch sử, executor lặp 69/71 và đổi lệnh ghi 2 lần. Thay đổi hành động là tín hiệu phản ứng với tình huống, chưa xác nhận sửa đúng. Các lần lặp trong cùng chuỗi có phụ thuộc lẫn nhau.

| Task | Quan sát từ trace | Bài học |
|---|---|---|
| Retail 030 | 42 lần xem cùng một lệnh đổi ván trượt. Reviewer đòi xác nhận đổi vòi tưới dù khách đã đồng ý cả hai ở e29. Không có lệnh đổi nào đến simulator. Hết thời gian. | Reviewer phản đối nhầm, đồng thời hệ thống có thể khởi tạo lại chuỗi sửa sau khi rút lệnh. |
| Airline 034 | 28 lượt review. Ban đầu executor tính sai. Sau đó executor nêu 503 USD giảm còn 317 USD, hoàn 186 USD, khách xác nhận. Reviewer tiếp tục phản đối. Hết thời gian. | Cần phân biệt bản nháp hiện tại với lỗi trước. |
| Telecom 014 | 12 review cùng lệnh nạp 2 GB. 4B chấp nhận cả 12. JEV trả sửa 11 lần và chuyển nguyên lời khẳng định lệnh đúng cho executor. Cuối cùng task đạt. | Quyết định và lời giải thích mâu thuẫn. Giới hạn hai lần sửa cục bộ không chặn vòng lặp. |
| Airline 041 | Sáu đề xuất đều chỉ có một hành khách. Một lần 4B chấp nhận, JEV cho chạy và tool báo sai số người. Các lượt sau tiếp tục chẩn đoán nhầm. | Đã chuyển đúng ca sang review nhưng thiếu năng lực đối chiếu danh sách. |
| Retail 074 | Khách yêu cầu bốn món. Executor liệt kê ba, khách xác nhận ba. JEV cho qua ngay. | Bỏ sót yêu cầu ban đầu ở bước sàng lọc. |
| Retail 011 | Task đạt. Bản nháp native đã dùng thẻ gốc. Sau phản đối, executor giải thích điều kiện rồi chuyển người thật. | Không đồng nhất với lần sửa PayPal trong phép phát lại. |
| Telecom 018 và 020 | 018 dừng sau khi mở lại thuê bao, thiết bị chưa kết nối. 020 thỏa điều kiện môi trường nhưng thiếu hành động chuyển người thật mà evaluator yêu cầu. | Thành công cục bộ của công cụ chưa chứng minh đã đạt mục tiêu. |
| Retail 035 | V4 ghi đúng địa chỉ người dùng mô phỏng cung cấp và xác nhận, khác địa chỉ trong nhánh Single. DB không khớp. | Người dùng có thể trả lời khác khi hội thoại thay đổi dù giữ nguyên seed. |
| Airline 021 và Telecom 050 | Đều hết bước, không có review. Airline 021 gọi tìm chuyến bay thẳng 66 lần. | Reviewer lệnh ghi không xử lý được vòng lặp đọc hay chẩn đoán. |

## 5. Quyết định thiết kế

**Dừng V4 hiện tại ở Pilot54.** Chưa có cơ sở mở rộng lên 200 task hay thay Single bằng V4. Giữ Single đóng băng, V3.1 làm mốc routing cũ. Nếu cần một đối chứng review, dùng đúng Jev-LiteMAS cải tiến trên tập đã ghép cặp. Không kết luận mọi kiểu dynamic routing đều kém từ thí nghiệm này.

Nếu tiếp tục nghiên cứu reviewer SLM, chỉ thử lại trên trace trước khi chi cho native. Giữ quyền STOP và quyền chọn expert của JEV. Đề xuất hai thay đổi có thể kiểm chứng riêng.

1. Nếu cùng tác giả, cùng lệnh và cùng bằng chứng đã bị trả, cho JEV thấy quyết định vừa rồi và yêu cầu chọn một bước có thể thay đổi thông tin, hoặc quyết định cho chạy hay dừng. Không tự thực thi, không tự chuyển expert, không làm mới hạn mức sửa bằng cách rút rồi đề xuất lại. Theo dõi thêm bằng chứng mới và số lần lặp trong cùng trạng thái.
2. Tách lý do trả sửa khỏi verdict của reviewer. Nếu JEV bác một ACCEPT, cần có điểm bất nhất cụ thể mà executor có thể đối chiếu. Nếu không có, trả quyền cân nhắc cho router với các lựa chọn còn lại. Không gửi yêu cầu sửa kèm lời khẳng định đề xuất đúng. Kiểm tra cả trường hợp reviewer phản đối sai và trường hợp bỏ sót lỗi thật.

Chỉ cân nhắc pilot mới khi phát lại chứng minh có thêm hành động sửa đúng, tránh chặn nhầm các lệnh đã sửa và không tiếp tục vòng lặp khi bằng chứng đứng yên. Phải dùng trạng thái chưa dùng để chọn prompt nếu muốn đánh giá khả năng tổng quát hóa.

## Chi phí của đợt kiểm chứng

Phát lại dùng 0,08931 USD OpenRouter và Pilot54 dùng 0,32838 USD theo trace. Tổng chi phí API ghi nhận xấp xỉ 0,418 USD. Mức sử dụng Modal của cả tài khoản tăng khoảng 1,45 USD trong khoảng theo dõi, gồm cả thời gian khởi động và tự thu hồi. Không cộng thêm chi phí lịch sử trong bảng. Pilot chạy khoảng 22 phút 20 giây với tối đa 8 task song song. Hai endpoint L4 đều đã về 0 container sau khi chạy. Có bốn lần gặp ServiceUnavailableError ở user simulator, đã thử lại. Giữ nguyên toàn bộ 54 điểm, gồm cả hai timeout và hai lần hết bước.

## Kiểm tra lại

Chạy `python -B routerlab/scripts/audit_tau2_v4.py` từ thư mục gốc để đối chiếu bản nháp, phản hồi, điểm và chi phí mà không gọi model. Thêm `--export` để tạo lại ba CSV khi có đủ 54 kết quả. Cần các checkpoint cục bộ trong `routerlab/runs/tau2_global`, gồm `v4-probe55-s42`, `v4-jev-qwen2b-review4b-pilot54-s42` và các lần chạy tham chiếu. Các CSV không chứa nội dung hội thoại.

[Phát lại](../scripts/probe_tau2_v4.py) · [Biến thể chọn hành động](../scripts/probe_tau2_v4_mask.py) · [Biến thể reviewer](../scripts/probe_tau2_v4_evidence.py) · [Chạy native](../scripts/run_tau2_v4.py) · [Kiểm toán](../scripts/audit_tau2_v4.py) · [Triển khai 4B](../deploy/modal_tau2_reviewer.py)
