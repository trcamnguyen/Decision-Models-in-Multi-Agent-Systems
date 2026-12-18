# τ²-Bench Telecom · Native Single trên Pilot24

> Bản lưu theo giai đoạn. Các đường dẫn trace nội bộ đã lược bỏ. Xem [báo cáo tổng hợp](../../docs/TAU2_DEVELOPMENT_REPORT_VI.md) và [hướng dẫn bản công khai](../../docs/TAU2_REPRODUCTION_VI.md).

Ngày 17/12/2026, **Native Single và Enhanced Single cùng đạt 24/24, JEV V1 đạt 22/24**. Chỉ chạy mới Native Single. Hai đối chứng dùng lại kết quả đã lưu. Đây là một trial trên tập phát triển, không phải kết quả của Native Single trên Official50.

## So sánh ghép cặp

| Chỉ số | Native Single | Enhanced Single | JEV V1 |
|---|---:|---:|---:|
| Pass theo native reward | 24/24 | 24/24 | 22/24 |
| Lượt gọi Qwen | 430 | 443 | 455 |
| Lượt gọi router | 0 | 0 | 476 |
| Token Qwen | 4.064.120 | 4.171.720 | 3.896.017 |
| Trong đó token đầu ra Qwen | 44.214 | 38.947 | 36.815 |
| Token Qwen + router | 4.064.120 | 4.171.720 | 5.706.890 |
| Tool call assistant | 139 | 138 | 147 |
| Lượt gọi caller | 537 | 561 | 590 |
| Tool call caller | 222 | 233 | 258 |
| Kết thúc bởi caller / agent | 24 / 0 | 24 / 0 | 3 / 21 |
| OpenRouter cho caller, USD | 0,015486 | 0,012975 | 0,013122 |
| OpenRouter cho router, USD | 0 | 0 | 0,074494 |

Đã kiểm tra đủ 72 lượt có điểm, cùng 24 ID, task native, ngữ cảnh ngôn ngữ và persona, policy, manifest, seed 42, giới hạn 150 bước, mã nguồn chung và phiên bản τ²-Bench. Mọi lượt caller đều qua Together. Không có tool result báo lỗi. Hai task chỉ hai Single pass là 036 và 037, đều trượt điều kiện gửi MMS ở JEV. Không có task chỉ JEV pass. Mức chênh này chưa đủ để kết luận về ưu thế tổng quát.

Native dùng trực tiếp `llm_agent` của τ²-Bench, ở chế độ dual-control. Giữ Qwen3.5-9B BF16 trên Modal và DeepSeek V4.1 Flash 1214 làm caller. Đây là thiết lập đối chứng theo agent gốc trên English text-v1, không tái lập toàn bộ cấu hình paper 2025. Native không nhận prompt nối thêm, không ép `parallel_tool_calls=False` từ RouterLab và không xóa văn bản kèm tool. Cả ba cấu hình giữ `enforce_communication_protocol=False`. Vì thay đổi đồng thời nhiều thành phần, kết quả không tách được tác động riêng từng thành phần.

Native giữ văn bản ở cả 139/139 lượt gọi tool. Mỗi lượt chỉ có một tool. Orchestrator xử lý theo nhánh tool, vì thế văn bản lưu trong trace chưa chứng minh caller đã nhận nội dung đó. Enhanced loại văn bản ở 75/138 lượt, JEV ở 73/147 lượt. Native không có lỗi runtime trong 24 lượt có điểm. Lần khởi tạo đầu hết bộ nhớ trước khi ghi được episode nào. Trình chạy đã chuyển sang nạp tuần tự và tối đa bốn tiến trình thực thi.

Với cùng seed, câu đầu của caller khác nguyên văn giữa Native và Enhanced ở 17/24 task, giữa Native và JEV ở 21/24 task. Một số khác biệt chỉ là cách diễn đạt, một số làm thay đổi thông tin có sẵn. Không dùng chênh lệch số lượt để quy kết quan hệ nhân quả. 20 task chấm theo ENV_ASSERTION, 4 task dùng thêm ACTION. Điểm tối đa chưa chứng minh mọi phát ngôn và quyết định đều có bằng chứng.

## Đọc trace

| Task | Quan sát | Hệ quả cho thiết kế |
|---|---|---|
| 006 | Native dùng 26 lượt, Enhanced 16, JEV 14. Caller của Native muốn kiểm tra nguyên nhân trước khi mua thêm data. Sau các kiểm tra, Native đọc lại usage và nạp 2 GB theo xác nhận. | Giữ kết quả cũ cùng ý kiến của caller. Phân biệt trì hoãn mua với đã giải quyết vấn đề. |
| 035 Native · 035 JEV | Native bật roaming phía nhà mạng khi chưa có lời xác nhận đang ở ngoài mạng nhà. JEV hỏi, nhận xác nhận ở Pháp, chuyển từ Mobile sang Account tại lượt 18 rồi kiểm tra MMS thành công. | Đây là ví dụ phối hợp có ích về căn cứ hành động dù cả hai cùng pass. Không kết luận Native vi phạm policy chỉ từ việc thiếu câu hỏi. |
| 036 Native · 036 JEV | Caller Native và Enhanced nói đang ở Pháp ngay từ đầu. Caller JEV không cung cấp dữ kiện đó lúc mở đầu. JEV chọn Mobile 21 lượt đầu, chuyển Account ở lượt 32, sau đó chuyển nhân viên mà chưa bật roaming nhà mạng. | Cần phân biệt dữ kiện chưa biết với câu trả lời phủ định. Việc chọn sai vai chỉ là một khả năng. |
| 037 Native · 037 Enhanced · 037 JEV | Caller Native nhắc lại khác biệt giữa máy và nhà mạng sau khi agent nêu vấn đề. Enhanced từng tự khẳng định khách không đi nước ngoài rồi vẫn bật roaming. JEV có cả hai bằng chứng nhưng chuyển nhân viên ở lượt 20, chọn Account ở lượt 21. | Cần bảo toàn nguồn của từng trạng thái. JEV không chọn STOP ở task này. |
| 050 | Native dùng 35 lượt Qwen. Caller kiểm tra MMS 7 lần. Agent tra quota ở lượt 24, nạp ở lượt 27, bật roaming nhà mạng ở lượt 31. Caller chỉ nêu vị trí ở giai đoạn cuối. | Đo độ trễ phát hiện các vấn đề chéo. Một lần thử lại sau thay đổi có thể hợp lý, không coi mọi lần lặp là lỗi. |

## Tài nguyên và tái kiểm tra

Khoảng từ lúc simulation đầu bắt đầu đến khi simulation cuối kết thúc là 808,64 giây. Với [đơn giá Modal](https://modal.com/pricing) cho 1 L40S, 2 core và 16 GiB, dùng khoảng này làm đại diện cho thời gian cấp tài nguyên cho ra 0,497 USD. Nếu container chờ thêm đủ 300 giây thì cộng khoảng 0,184 USD. Cộng phí caller, dự toán khoảng 0,51–0,70 USD. Đây không phải hóa đơn hay giới hạn chi phí. Không có số liệu phân bổ thực tế cho thời gian khởi động, lưu lượng, lần khởi tạo lỗi hoặc chi phí dùng chung. Các thời lượng chạy cũ khác mức song song và trạng thái GPU nên không dùng để xếp hạng tốc độ.

Từ thư mục gốc dự án, chạy lại kiểm tra offline bằng `python -B routerlab/scripts/compare_telecom_native_pilot.py`. Trình chạy dùng Python trong môi trường τ²-Bench đã cài, biến TAU2_ROOT trỏ đến checkout đã ghim và PYTHONUTF8=1. Không có cờ `--run` thì chỉ preflight. Cờ `--run --jobs 4` bỏ qua task đã có điểm.

Đối chiếu từng task · Metrics Native · Protocol · [Thiết kế V2](../../docs/TELECOM_MAS_V2_DESIGN_VI.md)
