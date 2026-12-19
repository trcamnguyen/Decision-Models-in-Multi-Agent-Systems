# τ²-Bench · Kiến trúc chung để so sánh decision model

**Quyết định hiện tại** · Dùng Jev-LiteMAS với chế độ sửa `prerequisite` làm kiến trúc chung cho Airline, Retail và Telecom. Giữ Global Single Dual làm baseline đóng băng. **Tạm dừng V4 ở Pilot54** và lưu các script cùng kết quả để đối chiếu. Chưa triển khai V4.1 hay đổi reviewer sang Qwen 9B.

## Câu hỏi nghiên cứu

Khi giữ cố định expert, reviewer, cách chuyển feedback và môi trường, việc thay decision model ảnh hưởng thế nào đến tỷ lệ giải được task, độ tin cậy và chi phí? JEV là cấu hình tham chiếu đã chạy. Trong báo cáo mới, ghi tên kiến trúc và checkpoint decision model thành hai trường riêng.

## Luồng xử lý cố định

1. **Định tuyến**. Từ hội thoại và kết quả công cụ đã công khai, decision model chọn một trong ba executor theo miền hoặc STOP. Không cấp nhãn miền thật của task cho router. Mỗi executor dùng Qwen3.5-2B và bộ công cụ theo vai trò.
2. **Sàng lọc**. Tin nhắn, lệnh đọc và chuyển nhân viên đi trực tiếp. Khi đề xuất có lệnh ghi, giữ nguyên cả nhóm lệnh trước khi thực thi. Cùng decision model nhận bản nháp, bằng chứng và policy. PASS cho thực thi, ESCALATE chuyển bản nháp sang reviewer.
3. **Review độc lập**. DeepSeek V4.1 Flash 1214 qua Together quyết định ACCEPT hoặc REVISE. ACCEPT cho chạy đúng bản nháp. REVISE trả nhận xét và bản nháp cho tác giả. Không có một lượt phán quyết thứ hai của router sau review. Reviewer không chọn expert, không gọi tool và không chấm điểm task.
4. **Sửa cục bộ**. Executor xử lý điều kiện đầu tiên chưa thỏa trong khối feedback riêng. Lệnh ghi mới phải qua sàng lọc lại. Sau tối đa hai lần sửa liên tiếp, rút đề xuất chưa duyệt và trả quyền điều phối cho router. Nếu router chọn lại tác giả ở cùng trạng thái, chuyển tiếp feedback. Giới hạn này áp dụng cho từng chuỗi sửa và vẫn có thể phát sinh vòng lặp khi router quay lại cùng vai.
5. **Kết thúc**. Router giữ quyền STOP ở bước định tuyến. Phê duyệt một thao tác không xác nhận toàn bộ yêu cầu của khách đã hoàn thành. Không gửi bản nháp bị bác hay nhận xét riêng tới caller và evaluator.

Cách phân quyền dựa trên [Jev-LiteMAS, mục 4.3](https://arxiv.org/pdf/2610.21411#page=5). [Bảng 4](https://arxiv.org/pdf/2610.21411#page=8) đo khả năng phát hiện lỗi được chèn vào MATH và MBPP+. Cần đánh giá riêng khả năng tạo chỉ dẫn sửa trên τ²-Bench.

## Khi thay decision model

| Thành phần | Quy ước |
|---|---|
| Biến thay đổi chính | Thay cùng một checkpoint ở cả hai hợp đồng `ROUTE` và `SCREEN`. Nếu chỉ thay một trong hai, ghi rõ đó là cấu hình tách vai. |
| Giao diện | Giữ nguyên trạng thái quan sát, thứ tự và nội dung ứng viên, policy, quyền STOP và điều kiện sàng lọc. Lưu lựa chọn, model thực tế, lỗi, token, thời gian và xác suất nếu có. Không suy diễn lý do bằng văn bản từ xác suất. |
| Các hằng số | Cùng expert, công cụ, reviewer, caller, evaluator, chế độ Dual, feedback `prerequisite`, seed 42, một trial, tối đa 150 bước, 10 lỗi và 900 giây mỗi episode. |
| Đầu ra | Tách thư mục và khóa protocol theo cấu hình. Không trộn kết quả với lần chạy JEV. Chỉ thử lại lỗi hạ tầng chưa được chấm. Giữ cả điểm 0 do timeout và hết bước. |
| Đánh giá | So khớp theo miền và ID gốc. Báo số thắng, thua, hòa, khoảng tin cậy và McNemar ghép cặp. Kèm task đạt sạch lỗi, lỗi tool, review, lệnh lặp, STOP, token, thời gian, chi phí API và GPU. |

[Core](../src/routerlab/tau2_jev_litemas.py) tạo hai adapter trong `attach` qua [lớp decision model](../src/routerlab/decision_models.py). [Runner Global200](../scripts/run_tau2_global200.py) ghi nhận cấu hình JEV đã chạy. Bản này chưa cung cấp CLI chuyển checkpoint tùy ý. Khi bổ sung model mới, truyền cấu hình vào cả hai adapter, kiểm tra miền lựa chọn và ghi protocol riêng. Giữ nguyên cấu hình JEV để tái lập kết quả.

## Bằng chứng và giới hạn

| Mốc | Kết quả | Cách sử dụng |
|---|---|---|
| [Pilot54](TAU2_DEVELOPMENT_REPORT_VI.md) | Single 40, V3.1 43, Jev-LiteMAS Core ban đầu 37 | Đối chứng lịch sử. Core ban đầu dùng cách chuyển feedback cũ. |
| [13 task phát triển](TAU2_JEV_ACTION_RESULTS_VI.md) | Hai lượt `prerequisite` đều đạt 8/13, lần lượt 32 và 20 review | Tập đã chọn từ những task Core từng gọi reviewer. |
| [Global200](TAU2_GLOBAL200_RESULTS_VI.md) | JEV + Jev-LiteMAS 156/200, Single 142/200. Có 36 thắng và 22 thua. | Mốc so sánh chính. Khoảng tin cậy 95% cho chênh lệch là −0,5 đến +14 điểm phần trăm, p = 0,08695. |
| [V4 tạm dừng](TAU2_V4_RESULTS_VI.md) | V4 đạt 39/54. Cả sáu task thắng Single đều không gọi reviewer. Ba task chiếm 82/98 review. | V4 đổi cả reviewer và quyền phán quyết. Không thể quy toàn bộ chênh lệch cho backbone. |

Trong Global200, hệ thống chỉ lặp nguyên lệnh ở 5/65 lượt chuyển feedback quan sát được. Trong V4, riêng Telecom 014 có 11 lần router trả sửa dù reviewer đã chấp nhận. Vì vậy giữ reviewer quyết định nhánh sửa như cấu hình Global200. Chưa có bằng chứng rằng chỉ thay reviewer sẽ giải quyết mọi vòng lặp.

Không task nào trong Global200 sử dụng nhiều hơn một executor miền. Kết quả chưa tách riêng lợi ích của chọn miền, giới hạn công cụ, review và định tuyến lại từng lượt. Không ghép điểm Pilot54 với Global200. Khi dùng lại Global200 sau khi xem kết quả, cần nêu rõ lịch sử sử dụng tập này.

[Hướng dẫn kiểm tra](TAU2_EXPERIMENTS_VI.md#kiem-tra) · [Manifest 200 task](../manifests/tau2_global200_s42.json) · [Bảng ghép cặp](TAU2_GLOBAL200_MATCHED.csv) · [Giao thức V4 lưu trữ](TAU2_V4_PROBE_PLAN_VI.md)
