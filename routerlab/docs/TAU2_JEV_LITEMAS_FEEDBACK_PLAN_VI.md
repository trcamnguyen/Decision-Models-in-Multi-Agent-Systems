# Kế hoạch giữ phản hồi sửa lỗi cho expert trong Jev-LiteMAS Core

> Bản lưu theo giai đoạn. Các đường dẫn trace nội bộ đã lược bỏ. Xem [báo cáo tổng hợp](TAU2_DEVELOPMENT_REPORT_VI.md) và [hướng dẫn bản công khai](TAU2_REPRODUCTION_VI.md).

**Quyết định** — Giữ Qwen3.5-2B, JEV và DeepSeek Reviewer. Sửa trước việc expert mất phản hồi khi router chọn lại cùng vai. Dùng trace Pilot54 đã lưu để đo hiện trạng. Chưa chạy lại pilot hay thay cơ chế chọn expert.

## 1. Hai vấn đề cần tách riêng

**Expert không nhận lại phản hồi sau khi hủy nháp.** Trong 60 lần hủy vì hết lượt sửa cục bộ, một lần kết thúc ở cuối trace. Cả 59 lần còn lượt tiếp theo, router thấy phản hồi, chọn lại đúng expert trên cùng lịch sử công khai và expert tạo lại đúng lệnh cũ. Cả 59 lượt đó đều thiếu trường `received`. Trong [Core.generate_next_message](../src/routerlab/tau2_jev_litemas.py#L92), nhánh điều phối xóa `last_review` sau khi router chọn vai. Chỉ nhánh có `depth > 0` mới thêm phản hồi vào prompt expert. Đây là lỗi truyền thông tin có thể xác nhận từ mã và trace.

**Expert đã nhận phản hồi nhưng vẫn lặp lệnh.** Trong 139 lượt sửa trực tiếp, 126 lượt lặp nguyên tool và đối số. Đây là nhóm khác với 59 lượt trên. Ví dụ, Telecom 021 có 35 lượt sửa trực tiếp lặp lệnh khôi phục đường dây và 17 lần quay lại sau hủy. Reviewer yêu cầu xác minh thanh toán. Expert không lấy thêm bằng chứng và task hết bước. Việc giữ phản hồi chỉ khắc phục đường truyền bị đứt. Chưa biết nó có giúp expert thay đổi hành động hay không.

## 2. Thay đổi tối thiểu đề xuất

Chỉ sửa [đoạn xử lý bản nháp và tạo prompt](../src/routerlab/tau2_jev_litemas.py#L92). Tách việc **có phản hồi cần đọc** khỏi **độ sâu vòng sửa**.

1. Khi hủy nháp, giữ lại bản nháp, phản hồi gần nhất và vị trí lịch sử công khai `at`. Dùng lại `last_review`, trong đó bản nháp đã có `author`. Không tạo thêm bộ nhớ hoặc gọi model để tóm tắt.
2. Nếu router chọn lại đúng tác giả khi `at` chưa đổi, chuyển phản hồi đó vào `received` và dùng cùng hướng dẫn sửa như lượt trực tiếp. Ghi nguồn phản hồi là lượt đã hủy để phân biệt với `repair_of`. Giữ nguyên giới hạn sửa cục bộ, quyền chọn vai và STOP của JEV.
3. Không chuyển ghi chú sang vai khác. Khi lịch sử công khai thay đổi, dùng bằng chứng mới để đánh giá lại. Không coi phản hồi cũ là lệnh bắt buộc. Ở Telecom 035, việc khách xác nhận đang ở Pháp làm thay đổi căn cứ bật roaming. Vì vậy không cấm vĩnh viễn một lệnh đã bị bác.

**Điều kiện nghiệm thu khi triển khai** — Dùng lại 59 tình huống trên để kiểm tra phần dựng prompt bằng dữ liệu đã ghi, không gọi model. Cả 59 prompt phải chứa đúng nháp và phản hồi dành cho expert, không lộ ghi chú cho caller hay evaluator. Kiểm tra này chỉ xác nhận việc giao phản hồi. Không dùng output cũ làm kết quả của prompt mới.

## 3. Chỉ số tính được từ các run hiện có

Đã đối chiếu 54 file `dual/<id>/trajectory.json` với [bảng lượt sửa](../reports/tau2/repair_audit.json) và [bảng bản nháp](../reports/tau2/drafts.csv). Chỉ tính các episode đã chấm. Từ 200 REVISE có 139 lượt trả expert sửa, 60 lượt hủy và một lượt chưa xử lý khi hết bước.

| Chỉ số | Kết quả quan sát |
|---|---:|
| Phản hồi khớp với Reviewer trong lượt sửa trực tiếp | 139/139 |
| Phản hồi được chuyển lại cho expert sau hủy, cùng vai và cùng lịch sử | 0/59 |
| Lặp đúng lệnh ghi ngay sau khi nhận phản hồi | 126/139 (90,65%) |
| Tạo lệnh ghi khác ngay trong lượt sửa | 0/139 |
| Hỏi khách hoặc xin xác nhận | 12/139 (8,63%) |
| Gọi tool đọc | 1/139 (0,72%) |
| Lặp ở lượt sửa đầu tiên của mỗi cặp trạng thái và nháp | 11/18 (61,11%) |
| Token Qwen của 139 lượt sửa, gồm đầu vào và đầu ra | 1.571.875 |
| Trong đó, token Qwen của 126 lượt lặp | 1.441.889 |

**Cách đếm.** Ghép `repair_of` với lượt đề xuất gốc và đối chiếu `received.feedback` với `review.feedback`. So sánh danh sách tên tool và đối số, bỏ qua ID sinh tự động và thứ tự khóa JSON. Giữ thứ tự phần tử trong mảng. Với lượt không ghi, đối chiếu tin nhắn assistant thực sự được gửi. Token lấy từ `raw_data.usage.total_tokens` của lượt sửa, đã nằm trong tổng token Qwen của pilot.

Để giảm ảnh hưởng của vòng lặp, nhóm theo ID task, `at` và nội dung nháp, rồi lấy lần sửa đầu mỗi nhóm. Có 18 nhóm thuộc 10 task. Con số 90,65% mô tả chi phí hành vi lặp theo lượt. Con số 61,11% mô tả phản ứng đầu tiên. Không coi 139 lượt là 139 trường hợp độc lập.

## 4. Chỉ số cần đọc và gán nhãn trên trace cũ

- **Sửa đúng, sửa hại, bác bỏ feedback sai.** Cần xác định nháp ban đầu đúng hay sai, phản hồi có căn cứ không và hành động sau có giải quyết đúng vấn đề không. Có thể đánh giá trên 18 nhóm đã lưu, ghi riêng ca thiếu bằng chứng. Không dùng điểm cuối task để gán nhãn cho từng lần sửa. Airline 041 đã bổ sung hành khách bị thiếu sau khi hỏi lại nhưng vẫn trượt do [thứ tự danh sách](../reports/tau2/order_check.json).
- **Thu thập bằng chứng hữu ích.** 13/139 lượt chuyển sang hỏi hoặc đọc chỉ đo hành vi. Telecom 037 có lượt yêu cầu khách dùng tool họ không có. Cần đọc câu trả lời hoặc kết quả tool trước khi tính là có thêm bằng chứng.
- **Token trên mỗi lần sửa thành công.** Đã có lượng token, chưa có số lần sửa thành công được xác nhận. Không lấy số task đạt hoặc số lệnh thay đổi làm mẫu số.

Không cần inference mới để đánh giá hành vi cũ. Chỉ dữ liệu phát sinh sau khi sửa mới cho biết tác động của thay đổi lên hành vi và điểm benchmark. **Chọn động expert chuyên sửa lỗi là hướng mở rộng sau**, khi đã xác nhận phản hồi tới đúng expert và phân biệt được sửa đúng với lặp lại hoặc làm sai thêm.
