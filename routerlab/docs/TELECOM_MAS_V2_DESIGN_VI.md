# Telecom MAS V2 · Định tuyến theo bằng chứng trong hệ SLM

> Bản lưu theo giai đoạn. Các đường dẫn trace nội bộ đã lược bỏ. Xem [báo cáo tổng hợp](TAU2_DEVELOPMENT_REPORT_VI.md) và [hướng dẫn bản công khai](TAU2_REPRODUCTION_VI.md).

**Trạng thái ngày 17/12/2026 — thiết kế đề xuất, chưa triển khai hoặc chạy V2.** Pilot24 là tập phát triển. Cả hai Single đều đạt 24/24, nên chưa quan sát được lỗi điểm số của Single để khẳng định MAS khắc phục. Hai mục tiêu trước mắt là phục hồi các tình huống JEV V1 xử lý kém và giảm chi phí điều phối mà vẫn giữ chất lượng giải task.

## 1. Căn cứ thiết kế

| Quan sát | Giả thuyết có thể kiểm tra | Thử nghiệm |
|---|---|---|
| 035 JEV hỏi đúng dữ kiện, chuyển đúng vai. 036 và 037 có dữ kiện nhà mạng nhưng xử lý muộn hoặc sau transfer. | Một thẻ chuyên môn chung chưa giúp router phân biệt trạng thái theo nguồn và quyền hành động. | Chỉ đổi cách trình bày bằng chứng cho router, giữ đội worker và tần suất V1. |
| 006 caller trì hoãn mua. 050 có nhiều vấn đề đồng thời, kiểm tra MMS nhiều lần. | Khi hội thoại dài, worker dễ dành quá nhiều lượt cho một nhánh mà quên dữ kiện khác. | Thử context tập trung theo chuyên môn với bằng chứng chéo luôn truy xuất được. |
| JEV V1 có 476 quyết định cho 455 lượt Qwen, tổng token worker và router cao hơn Native 40,4%. | Có thể giao nhiều bước tra cứu liên tiếp cho cùng một worker. | Thử giới hạn 2, 3 hoặc 4 lượt, đo thiệt hại và tiết kiệm thật. |
| Trên ToolSandbox, diễn giải sai về công cụ có thể lan từ worker qua parser đến router. | Cắt kênh tự đề xuất vai có thể giảm nhiễu cho bộ điều phối. | Chỉ dùng nhật ký thực thi và thoại thật. Không thêm bước tạo báo cáo của SLM. |

Các hướng nghiên cứu tham khảo gồm [điều phối tập trung với giao tiếp hạn chế](https://arxiv.org/html/2601.11327), [định tuyến thích ứng](https://arxiv.org/abs/2505.18286) và [đối chứng cùng ngân sách](https://arxiv.org/abs/2604.02460). Các nghiên cứu trên môi trường khác chỉ tạo giả thuyết cho Telecom.

## 2. Phạm vi và luồng thực thi

Giữ Qwen3.5-9B cho mọi worker, cùng checkpoint và tham số suy luận V1. JEV quyết định trong tập hành động hữu hạn. DeepSeek Flash qua Together chỉ đóng vai khách hàng. Duy trì cùng phiên bản, evaluator, policy, ngân sách native, giao thức worker và miền tool thực cho các biến thể MAS. Không cần huấn luyện model mới.

```text
Caller hoặc kết quả tool của assistant
  → nhật ký quan sát công khai, chỉ ghi thêm
  → cập nhật các bản ghi theo nguồn và đối tượng
  → đến điểm định tuyến?
      có    → JEV chọn Account / Billing / Network / Mobile / STOP
      chưa  → tiếp tục worker đang tra cứu
  → chọn context của worker
  → một tin nhắn cho caller hoặc một assistant tool call
  → τ²-Bench thực thi và chấm theo cơ chế gốc
```

Không thêm planner, critic, verifier hoặc recovery agent trong lần thử đầu. Không trao quyền cho worker tạo nhãn nguyên nhân, kết luận đã xong, đề nghị agent tiếp theo hoặc tự chọn kỹ năng để điều khiển router. Không cho worker hoặc router xem mã task, persona ẩn, lời gọi và kết quả tool riêng của caller, policy solo, lời giải, số lượng lỗi được cài, reward hay assertion. Caller có thể mô tả trạng thái thiết bị bằng lời. Một tin nhắn của assistant chỉ chứng minh đã nói hoặc yêu cầu điều gì.

## 3. Sổ bằng chứng do runtime xây dựng

Giữ nguyên public event log. Tạo chỉ mục xác định từ các quan sát assistant được phép xem. Mỗi bản ghi có mã sự kiện, lượt, nguồn, đối tượng, trường, giá trị, trạng thái thực thi và tham chiếu thay thế nếu có. Khi không trích xuất chắc chắn, giữ nguyên trích đoạn và đánh dấu chưa biết. Không dùng một LLM khác để suy diễn.

| Nguồn | Nội dung giữ lại | Cách dùng |
|---|---|---|
| Tool đọc của assistant | JSON gốc, khóa customer, line, plan, bill và thời điểm | Gắn đúng thuê bao, tránh trộn nhiều line. Chưa xác định line thì giữ các ứng viên tách biệt. |
| Tool ghi của assistant | Đối số đã gửi, kết quả, lỗi, thời điểm | Chỉ xác nhận những thay đổi được kết quả hỗ trợ. Đánh dấu dữ liệu liên quan đã cũ nếu chưa biết giá trị mới. |
| Lời khách hàng | Câu mở đầu, yêu cầu, xác nhận, từ chối, kết quả kiểm tra được thuật lại | Giữ trích đoạn và lượt. Không tự diễn giải im lặng thành đồng ý. |
| Lời assistant | Câu hỏi, hướng dẫn và thông báo đã gửi | Không nâng một phỏng đoán thành dữ kiện. Văn bản kèm tool bị bỏ không tính là đã thông báo. |

Ví dụ dựa trên 037, rút gọn và thay mã tham chiếu để minh họa.

```json
{
  "line": "L1002",
  "carrier": {"roaming_enabled": false, "source": "assistant_tool", "ref": "e5"},
  "device": {"quote": "data roaming is enabled", "source": "caller", "ref": "e19"},
  "travel": {"status": "unknown"}
}
```

Ba trường độc lập. Việc bật trên máy không ghi đè trạng thái thuê bao, cũng không chứng minh khách đang đi nước ngoài. Ví dụ này không tạo luật bắt buộc gọi Account, bật roaming hay hỏi vị trí. Router và worker vẫn tự quyết định từ policy và bằng chứng.

Với dữ liệu cước, giữ usage cùng hạn mức, giá theo plan, lời khách hàng về số GB và giao dịch đã thực hiện. Một yêu cầu kiểm tra trước khi mua vẫn phải hiện khi quay lại nhánh cước. Không tự tạo chấp thuận, tính tiền hay thực hiện ghi bằng mã điều phối.

## 4. Phân chia context và hành động

Giữ nguyên bốn role và quyền tool của V1 trong lần thử đầu để đo tác động của context. Theo [contracts.py](../src/routerlab/telecom/contracts.py), Account có 11 tool, Billing 9, Network 5, Mobile 6. Single có 13. Chỉ Account ghi trạng thái line, chỉ Billing ghi thanh toán hoặc nạp data. Network và Mobile hướng dẫn caller, không trực tiếp thao tác trên máy.

| Worker | Context được ưu tiên | Dữ liệu liên quan chéo cần duy trì |
|---|---|---|
| Account | Customer, line, dịch vụ, hạn chế thuê bao, lịch sử ghi | Tình trạng thiết bị do caller báo, thanh toán, vị trí nếu khách đã nói |
| Billing | Bill, plan, usage, đơn giá và lịch sử chấp thuận | Line đích, thay đổi gần đây, yêu cầu và phản hồi mới nhất |
| Network | SIM, sóng, chế độ mạng và kết nối do caller báo | Trạng thái thuê bao, dữ liệu và kết quả kiểm tra dịch vụ |
| Mobile | Data, MMS, cấu hình ứng dụng và phép thử chức năng | Trạng thái carrier, quota, kết nối và xác nhận từ khách |

Mọi worker thấy mục tiêu ban đầu, lượt mới nhất, dữ kiện chéo, lời đồng ý hoặc từ chối liên quan và kết quả thao tác đang chờ xử lý. Thử trước cách đưa các bằng chứng lên đầu trong khi giữ toàn bộ lịch sử và policy. Sau đó thử giảm lịch sử xuống tám tin nhắn thoại gần nhất cùng các cặp tool call–result liên quan và bằng chứng cần bảo lưu. Khi không xác định đúng đối tượng hoặc không ghép được tham chiếu, quay về lịch sử đầy đủ và ghi lại lý do. Không cắt lẻ một cặp tool. Tách riêng thí nghiệm rút gọn tài liệu kỹ thuật, luôn giữ quy tắc nghiệp vụ và các điều kiện bắt buộc.

## 5. Quyết định khi nào gọi router

V2 mặc định thử giao tối đa ba hành động liên tiếp. Chỉ tiếp tục ngay sau một lần đọc thành công bằng `get_customer_by_phone`, `get_customer_by_id`, `get_customer_by_name` hoặc `get_details_by_id` nếu chưa chạm giới hạn. Tất cả sự kiện khác đều trả lại quyền điều phối, gồm lời caller, lỗi, đọc quota, đọc hóa đơn và kết quả ghi. Không ép chuyển vai, không áp đặt thứ tự xử lý, không thêm cơ chế chống lặp.

**Quyền STOP** được giữ ở mọi lần gọi router. Giảm tần suất sẽ giảm số thời điểm có thể STOP. Vì vậy luôn giữ cấu hình gọi từng lượt để đo riêng sự đánh đổi này. Không dùng evaluator chặn STOP. Ghi rõ bằng chứng nào đã có tại thời điểm dừng hoặc khi chuyển nhân viên. Kiểm tra riêng trường hợp đã transfer nhưng chưa gửi thông báo theo policy.

Đếm lại các vị trí sau tra cứu trên trace JEV V1, đặt lại bộ đếm khi hết cụm hoặc gặp loại sự kiện khác.

| Trần hành động | Vị trí có thể giữ worker | V1 đổi vai tại đó | V1 STOP | Token router gắn với các vị trí |
|---:|---:|---:|---:|---:|
| 2 | 69 | 5 | 0 | 221.817 |
| 3 | 88 | 8 | 0 | 284.696 |
| 4 | 94 | 8 | 0 | 305.867 |

Ở trần 3, 88/476 quyết định tương ứng 18,5% lượt router và khoảng 0,01167 USD trong trace cũ. Không có tool tiếp theo vượt quyền của vai trước ở những vị trí này. Một worker khác vẫn có thể sinh hành động khác. Đây là thống kê trên đường đi đã ghi, không phải mức tiết kiệm đã đạt. Trần 4 thêm sáu vị trí, nên ưu tiên thử 3 trước. Dữ liệu và phép đếm.

## 6. Kế hoạch kiểm chứng

1. **Kiểm thử offline.** Kiểm tra nguồn dữ kiện và các cặp tool. Đổi thứ tự nhiều thuê bao, để caller sửa phát biểu, cho tool ghi lỗi và cho tool ghi thành công. Kiểm tra dữ kiện cũ không lấn át kết quả mới. Xóa hoặc thay đổi dữ liệu private thì input router và worker phải bất biến. Không tạo luật theo ID task.
2. **Thử từng thay đổi trên Pilot24.** Dùng JEV V1 làm mốc. B1 chỉ thêm chỉ mục bằng chứng cho router. B2 thêm context worker theo vai. B3 thử cụm tra cứu trên B2. Đo thêm V1 với riêng cụm tra cứu nếu cần phân biệt tương tác. Giữ cách xử lý mixed response của MAS V1 cho toàn bộ nhóm.
3. **Kiểm tra giá trị của routing.** Giữ bộ agent, bằng chứng, quyền, điểm ra quyết định và ngân sách. So JEV với quy trình phân công cố định theo giai đoạn và một router luật dựa trên sự kiện công khai. Giữ round-robin V1 làm đối chứng phụ. Một nhánh Single có cùng chỉ mục bằng chứng có thể tách lợi ích của context khỏi lợi ích của nhiều agent. Đóng băng hai baseline đã đo.
4. **Đánh giá độc lập.** Chốt cấu hình trước khi mở các task chưa dùng để phát triển. Nếu chạy 200 task theo manifest, báo cáo 001–050 riêng với 051–200 và kiểm tra lịch sử sử dụng từng task. Khớp task, seed, caller/provider và ngân sách. Lưu khác biệt ở đầu hội thoại. Không phát lại câu trả lời của một nhánh sau khi hành động đã khác. Nếu có ngân sách, dùng nhiều trial ghép cặp, báo khoảng bất định theo task.

Đo native pass, số thắng và thua ghép cặp, token vào/ra của từng model, phí caller và router, thời gian GPU, lượt caller, tool và chuyển người thật. Đánh giá bổ sung độ trễ từ bằng chứng đến lần xử lý có liên quan, hành động thiếu căn cứ và thông báo sau chuyển người thật bằng cách đọc trace. Tách lỗi hạ tầng chưa chấm khỏi reward 0. Nếu bão hòa accuracy, chỉ tuyên bố lợi ích về chi phí hoặc chất lượng hội thoại khi đo được trực tiếp. Nếu chỉ mục giúp Single tương đương MAS, cần ghi nhận kết quả đó.
