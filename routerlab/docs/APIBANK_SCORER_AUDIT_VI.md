# Kiểm định scorer API-Bank trước thí nghiệm

> Tài liệu giai đoạn trước. Xem [báo cáo ETP trên 242 nhiệm vụ](../reports/apibank/README.md) và [hướng dẫn hiện tại](../APIBANK_VI.md). Một số tệp kết quả trung gian chỉ lưu trong kho nội bộ.

**Quyết định ngày 18/12/2026.** Dừng dùng điểm từ scorer cũ để so sánh router. Bản validated-v1 đo đúng/sai của **một lời gọi kế tiếp theo lịch sử chuẩn** trên tập đã sàng lọc. Chỉ công bố điểm cuối sau khi đủ kết quả và giải quyết các ca cần đọc nội dung. Không ngoại suy thành tỷ lệ hoàn thành cả hội thoại hay điểm tái lập của paper.

[Scorer đã sửa](../src/routerlab/apibank/validated.py) · Đối chiếu từng điểm (lưu riêng) · Báo cáo máy đọc (lưu riêng) · [Các episode tách riêng](../configs/apibank/quarantine.json) · [Cách chạy](APIBANK_JEV_LITEMAS_PLAN_VI.md)

## Lỗi bác nhầm

Dùng cùng [manifest 150 episode](../manifests/apibank_jev_s42.json), cùng dữ liệu và trọng số ToolSearcher. Phát lại từ param_dict, qua parser, gọi tool và kiểm tra kết quả. Điểm replay của adapter cũ là 388/447. Bản sửa chấp nhận lại 49 ca, giữ 388 ca và còn 10 ca không khớp. Kết quả 437/447 chỉ đo khả năng tái thực thi nhãn.

| Nguyên nhân chính theo điểm | Số | Xử lý |
|---|---:|---|
| List bị chuyển thành chuỗi | 31 | 12 RecordHealthData, 9 meeting ngoài DeleteMeeting, 5 AddMeeting L3, 5 MovieRecommendations. Dùng literal có kiểu, cả khi list được bọc trong chuỗi. |
| DeleteMeeting đọc khóa time không có trong schema | 1 | So đủ sáu trường và kết quả, ánh xạ start_time sang time trong bản sao dành riêng cho checker. Đây cũng là ca có list. |
| Mất trạng thái giữa các lần gọi | 3 | Hai lần xác nhận ForgotPassword và một GetUserToken sau reset. Khôi phục các API trước đó trong phiên độc lập cho từng điểm. |
| QueryScene trả tên thiết bị viết thường | 3 | Chỉ chuẩn hóa hoa thường cho tên. Giữ nguyên mô tả và thứ tự. |
| ToolSearcher trả đúng công cụ nhưng mô tả đổi | 11 | So danh sách có thứ tự gồm tên và schema input/output theo khóa và kiểu. Chỉ bỏ phần văn bản mô tả. |
| ToolSearcher trả khác công cụ | 7 | Hai L2 và năm L3. Không thay kết quả truy xuất bằng nhãn. L2-081 tìm họp nhưng nhãn là BookHotel. |
| TimedSwitch và CancelTimedSwitch | 3 | Nhãn dùng device_id, công cụ nhận name. Không có căn cứ đồng nhất ID với tên. |

Căn cứ trong mã upstream đã ghim tại [parser](https://github.com/AlibabaResearch/DAMO-ConvAI/blob/faf754671f5b850e1b4d1ff870db37a6a2480df6/api-bank/api_call_extraction.py), [ToolManager](https://github.com/AlibabaResearch/DAMO-ConvAI/blob/faf754671f5b850e1b4d1ff870db37a6a2480df6/api-bank/tool_manager.py), [DeleteMeeting](https://github.com/AlibabaResearch/DAMO-ConvAI/blob/faf754671f5b850e1b4d1ff870db37a6a2480df6/api-bank/apis/delete_meeting.py) và [evaluator L1–2](https://github.com/AlibabaResearch/DAMO-ConvAI/blob/faf754671f5b850e1b4d1ff870db37a6a2480df6/api-bank/evaluator.py). Adapter cũ có thêm ràng buộc định dạng và kiểm tra tên so với một số đường chạy upstream. Không sửa checkout upstream.

## Lỗi cho qua nhầm

Tạo phản ví dụ từ các lời gọi tham chiếu trước khi chấm bằng hai phiên bản. Số trong bảng là số được tự động chấp nhận. Mỗi hàng dùng cùng lời gọi ở cả hai phiên bản.

| Phản ví dụ | Cũ | validated-v1 |
|---|---:|---:|
| Tên API sai | 0/447 | 0/447 |
| Thêm đối số không đặt tên sau tham số có tên | 388/447 | 0/447 |
| Khóa trùng với giá trị đầu sai | 388/447 | 0/447 |
| Đổi token sang tài khoản khác ở AddAgenda và AddReminder | 6/6 | 0/6 |
| EmailReminder đổi sang thông báo hủy họp | 6/6 | 0/6, cả 6 chờ duyệt |
| Sai mật khẩu hoặc công thức | 0/61 | 0/61 |

Regex cũ có thể bỏ qua phần thừa và ghi đè khóa trùng. [AddAgenda](https://github.com/AlibabaResearch/DAMO-ConvAI/blob/faf754671f5b850e1b4d1ff870db37a6a2480df6/api-bank/apis/add_agenda.py) kiểm tra một số trường và trạng thái thành công nhưng bỏ sót token. [EmailReminder](https://github.com/AlibabaResearch/DAMO-ConvAI/blob/faf754671f5b850e1b4d1ff870db37a6a2480df6/api-bank/lv3_apis/email_reminder.py) xóa content trước khi so sánh. Vì vậy đúng tên API và output success chưa đủ. Bản mới so tham số đã định kiểu trước khi thực thi. Chỉ chấp nhận một call, tham số có tên, không chạy biểu thức. Kiểm tra input, output và exception, đồng thời chạy checker trên bản sao để bảo toàn trace. Hai API tạo token hoặc mã đăng ký ngẫu nhiên dùng hợp đồng của checker và kiểm tra token hoặc ID được cấp.

## Kiểm tra nhãn độc lập với replay

Các lỗi sau vẫn có thể được 100% replay vì dữ liệu đầu vào và kết quả mong đợi cùng sai.

- L3-127-008 có ba lượt LikeCount cho 70, 80 và 90. Yêu cầu tổng 240, nhãn tính 30 / 3 cho 10.
- L1-047-002 có nội dung bắt đầu bằng “Don't forget…”. Nhãn SendEmail chỉ còn “Don”.
- L1-087-010 yêu cầu đổi giờ báo thức nhưng không đề cập 07:00 như nhãn. L1-037-002 và L2-049-002 cần thông tin đăng nhập chưa xuất hiện trong lịch sử.
- L3-135 không cho ngày và hành trình. L3-136 đến L3-139 tự giả định ở khách sạn một đêm. Đây là trường hợp thiếu căn cứ, chưa chứng minh mọi cách diễn giải khác đều sai.

Tách nguyên 27 episode, 100 điểm, gồm cả bước tốt thuộc episode đáng ngờ. Giữ 123 episode, 347 điểm, chia theo L1/L2/L3 là 135/31/181. Đây là lựa chọn bảo thủ sau khi xem dữ liệu, có thể làm thay đổi độ khó và cơ cấu API. Danh sách được cố định chung cho mọi phương pháp. Chưa có thẩm định độc lập của con người cho từng nhãn. Chỉ đưa lại episode khi có bằng chứng, phiên bản mới và kiểm định lại.

## Kiểm thử và cách đọc điểm

- Trên tập giữ lại, replay 347/347. Đảo thứ tự điểm, đổi thứ tự đối số và dùng giá trị đã định kiểu từ result.input cũng đạt 347/347. Thực hiện 3.004 phép biến đổi âm, trong đó 2.975 bị bác, 29 chuyển duyệt, 0 được tự động chấp nhận. Số này mô tả bộ thử đã tạo, không phải ước lượng tỷ lệ sai ngoài thực tế.
- Khi content, subject hoặc meeting_topic khác nhưng các trường còn lại và kết quả thực thi khớp, ghi needs_review và correct=null. Đọc lời yêu cầu, prefix và call mà không hiển thị phương pháp. Xác minh người nhận, thời gian, địa điểm, mục tiêu và thông tin bị thêm hay bỏ. Bảo toàn trace gốc và ghi kết luận riêng. Khi còn điểm chờ duyệt hoặc lỗi hạ tầng, strict_accuracy=null. possible_accuracy cho cận dưới và trên khi cho tất cả điểm chưa biết lần lượt sai hoặc đúng. Đây không phải khoảng tin cậy thống kê.
- Các phép chuẩn hóa chấp nhận một số biến thể như khoảng trắng trong công thức, kiểu số theo schema và từ khóa ToolSearcher truy xuất cùng chữ ký công cụ. Vẫn có thể bác cách viết khác hợp lệ, một thứ tự khác giữa các tác vụ độc lập, hoặc câu hỏi tương đương trong DocumentQA. Simulator có giới hạn, ví dụ NearbyRestaurants trả danh sách tĩnh. Đo trạng thái người dùng sau nhiều thao tác cần một giao thức khác.
- Chấm lại 32 dự đoán đã lưu, không gọi model. Cả bốn nhánh có 4 đúng, 3 sai và 1 chờ duyệt trên 8 điểm, tương ứng 50–62,5%. QueryScene được khôi phục. L3-100-004 cùng một nội dung email ở cả bốn nhánh. Đối chiếu trực tiếp cho thấy lời nhắc giữ đúng cuộc họp, giờ, phòng và người nhận nên tôi đánh giá là hợp lệ. Nếu chấp nhận nhận định này, cả bốn đạt 5/8. Chưa có người duyệt độc lập và không ghi đè điểm tự động.
- [Bộ kiểm định](../scripts/validate_apibank.py) ghi dấu vân tay code, tài nguyên và danh sách điểm. [Runner](../src/routerlab/apibank/__main__.py) kiểm tra trước inference, từ chối kết quả thiếu, thay đổi hoặc kiểm định thất bại. Legacy chỉ phục vụ đối chiếu offline. [Test hồi quy](../tests/test_apibank_scorer.py) bao phủ parser, sai tài khoản, thay output, trạng thái và ca chờ duyệt. Dữ liệu chạy nằm trong runs, không đưa token mô phỏng vào báo cáo công khai.
