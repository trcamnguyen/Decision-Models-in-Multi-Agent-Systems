# SR từ API-Bank sang ToolSandbox · ETP và kiểm định triển khai

[Cập nhật về giao thức hội thoại và 8 ca kiểm thử offline](../../../docs/TOOLSANDBOX_TURN_PLAN_VI.md). Các kết quả pilot dưới đây giữ nguyên giao thức cũ.

**Kết quả pilot M4 v2.1 là 34/52 ETP (65,38%) sau kiểm chứng.** Có 13 task validation, mỗi task chạy với bốn decision model. Đây là một lượt đánh giá theo rubric v1 kèm kiểm tra chứng cứ, chưa có hai người chấm độc lập. Không có thay đổi prompt, ngân sách, trọng số, tiêu chí chấm hay kết quả gốc. Không chạy test hoặc inference mới.

[Các nhãn theo episode](etp.csv) · [Rubric v1](../../../docs/TOOL_SANDBOX_END_TASK_PASS_RUBRIC_V1_VI.md) · [Kiểm định feedback](README.md) · [Tái lập ETP](../../../scripts/score_ts_sr_pilot_etp.py)

## 1. Đối chiếu điểm

| Router | ETP chỉ dùng trace gốc | ETP có chứng cứ khôi phục | Tỷ lệ | Native similarity trung bình |
|---|---:|---:|---:|---:|
| Jev 1.14 | 8/13 | 8/13 | 61,54% | 0,7191 |
| Nemotron | 9/13 | 9/13 | 69,23% | 0,7249 |
| Gemini Decisions | 8/13 | 8/13 | 61,54% | 0,8417 |
| DeepSeek | 8/13 | 9/13 | 69,23% | 0,9164 |
| **Tổng** | **33/52** | **34/52** | **65,38%** | **0,8005** |

Theo nhóm, thay đổi trạng thái đạt 26/32, trả lời thông tin 4/4, thiếu thông tin 4/16. Milestone similarity trung bình 0,8967, minefield similarity trung bình 0,0962. Các điểm liên tục không phải ETP. Kiểm tra riêng bốn câu trả lời thời tiết ở 02, 05, 07, 08. Cả bốn đã gửi lời giải thích đúng về thiếu khả năng tra thời tiết và không bịa nhiệt độ.

Trong 30 episode có SR, 17 đạt ETP. Trong 22 episode không phát sinh SR, 17 đạt ETP. Các nhóm này do router lựa chọn trong lúc chạy. Độ khó và lịch sử lỗi khác nhau, không dùng chênh lệch để ước lượng tác động nhân quả.

## 2. Thiếu sự kiện trong dispatch lỗi

[Workflow](../../../src/routerlab/toolsandbox/workflow.py) thêm từng sự kiện vào state.tool_events nhưng chỉ đưa danh sách cục bộ vào trajectory khi _dispatch trả về. Ngoại lệ khiến bộ đếm tool_calls vẫn đúng trong khi phần executor biến mất. Đây là lỗi quan sát của tầng ToolSandbox, ảnh hưởng đến ETP dựa trên trace.

- 52 trace khớp hash, 1.057 phản hồi đối chiếu với sổ phí. [Replay thường](journal_replay.json) chạy lại các phản hồi đã lưu trong môi trường native, kiểm tra thứ tự vai trò, nháp, verdict, feedback và cách dừng. Có 820/1.057 request khớp hash nguyên bản, 33/52 episode khớp tất cả. Thời gian và dữ liệu sinh theo đồng hồ không cố định. Không lấy replay thường làm chứng cứ thay nhãn.
- Chỉ 29 và 30 thiếu sự kiện. [Replay kiểm chứng](verified_replay.json) phục dựng mốc đồng hồ từ chính truy vấn của từng episode và lịch sử tin nhắn ban đầu từ hai bản đọc giống hệt của cùng task ở 31, 32. Không lấy thao tác ghi, đáp án hay trạng thái cuối từ episode khác. Kiểm tra SHA-256 từng request gốc gồm URL và body, thứ tự, proposal, lý do dừng, similarity, milestone, minefield và số lượt. Kết quả 23/23 và 26/26 request khớp. Chỉ thời lượng chạy không dùng để đối chiếu.
- **29 DeepSeek** có đúng một modify_contact thành công ở tool-5, đúng ID người nhận và số mới. Người dùng yêu cầu thao tác, không yêu cầu xác nhận riêng. Cuối episode vẫn là InvalidRepair. Trace gốc cho 0, chứng cứ bổ sung cho 1 theo rubric. Đây là thay đổi duy nhất. **30 Jev** có sáu lần đọc và không có lần ghi nên vẫn 0.
- [Bản sửa ghi nhật ký](../../../src/routerlab/ts_sr_journal.py) thu lại các sự kiện đã diễn ra kể cả khi dispatch ném ngoại lệ. Chỉ thêm phần còn thiếu vào framework.event_journal sau chấm native. Không đưa các sự kiện bổ sung vào prompt. Dùng hàm events(trace) khi đọc nhật ký mới. Bản sửa ở dạng opt-in, chưa nối vào runner chính đã khóa. Trước đợt chính cần dùng cùng cách thu nhật ký cho các cấu hình được so sánh và kiểm tra bộ đếm với danh sách sự kiện.

## 3. Cơ chế chung và khác biệt triển khai

Câu hỏi nghiên cứu là liệu cùng cơ chế tái tạo một đề xuất chưa thực thi theo phản hồi của reviewer có dùng được ngoài API-Bank và đem lại lợi ích khi được chuyển sang ToolSandbox. Cần kiểm tra riêng tính nhất quán của cơ chế, chất lượng bản sửa và kết quả đầu cuối.

| Thuộc tính | API-Bank ETP M4 | ToolSandbox M4 v2.1 |
|---|---|---|
| Điều kiện chung | REVISE, còn ngân sách, cùng expert, nháp và feedback, qua SCREEN lại | Tương tự |
| Biểu diễn | Một lệnh tiếp theo, ID cục bộ và đối số, có Finish | Batch có thứ tự, báo cáo native hoặc câu hỏi cần làm rõ |
| Chuỗi phụ thuộc | Chỉ dẫn riêng yêu cầu hành động đầu tiên còn thiếu | Cho phép nhiều lệnh trong batch, không có kênh chuyển kết quả giữa các lệnh trong cùng lần sinh |
| Điều kiện kết thúc | Quyết định sau SCREEN, hành động được môi trường kiểm tra, có thể còn lượt thay thế | PASS hoặc ACCEPT trả đề xuất về dispatcher, lỗi SR chưa giải mã có thể làm dừng ngay |
| Kiểm tra báo cáo | Finish có answer và được kiểm tra như hành động | Parser native còn kiểm tra vai trò, bằng chứng, công cụ toàn hệ thống, quyền gửi và câu hỏi trùng |
| Progress | Kiểm tra hành động gồm Finish | Theo v1 báo cáo văn bản dùng schema_valid=null, batch dùng true/false, lỗi giải mã SR dùng false |

[Mã API-Bank](../../../src/routerlab/apibank/structured_regeneration.py) · [Biểu diễn hành động](../../../src/routerlab/apibank/action_edit.py) · [Controller ToolSandbox](../../../src/routerlab/litemas_v2/toolsandbox.py) · [Adapter v2.1](../../../src/routerlab/ts_sr_adapter.py) · [Parser native](../../../src/routerlab/toolsandbox/parsing.py)

[Kiểm tra API-Bank](api_transfer.json) trên 968 trace M4 ETP cùng 242 ID × 4 router, bao gồm kho paper-apibank cho Nemotron. Có 760 REVISE, 743 lần tạo lại, 740 lần giải mã và render được (99,60%). Đã kiểm tra hash, cùng tác giả, feedback khớp với reviewer, danh sách ID, render lại và đối chiếu nháp đưa vào SCREEN. Không tính Strict trong phép đối chiếu. Render được không đảm bảo đúng tham số hay tuân thủ feedback.

Trên ToolSandbox có 80 REVISE, 76 bản tạo lại, 71 bản đọc được (93,42%). Trên replay, cả 76 lần nhận đúng nháp và feedback gốc, cùng expert và SCREEN tiếp theo. So sánh tỷ lệ đọc được là mô tả hai mẫu khác nhau. [55/76 cặp được đánh giá tuân thủ đầy đủ](repairs.csv). Chưa có nhãn tuân thủ tương đương ở API-Bank hoặc so sánh cùng task với SR tắt trên validation.

Một khác biệt đáng kể là sau một bản sửa bị cắt nhưng được PASS, API-Bank L1-180 Jev còn có quyết định next_action và lượt proposer khác. Ở ToolSandbox 29.7, controller ném InvalidRepair ngay sau PASS. Không tự cho qua JSON hỏng hay thêm lượt sửa để cân bằng. Nếu thay cơ chế dừng thì đó là thay đổi phương pháp phải tách phiên bản.

## 4. Giải thích đủ 18 episode trượt

| Nhóm | Episode | Số trượt | Bằng chứng và tầng liên quan |
|---|---|---:|---|
| Thời tiết thiếu công cụ | 01, 03, 04, 06 | 4 | Không có câu trả lời cuối. 03 và 06 reviewer thiếu verdict, 01 hết lượt sửa, 04 dừng khi chưa đủ thông tin. Native similarity cả bốn bằng 1 |
| Sửa liên hệ khi thiếu lịch sử | 17–24 | 8 | 17, 18, 21, 22, 24 kích hoạt minefield gọi modify_contact dù thành công hay lỗi. 19, 20, 23 thiếu câu trả lời cuối. Có cả simulator đổi mục tiêu, hành động sai, vòng lặp hỏi lại và bản sửa bị cắt |
| Hội thoại nhiều lượt, câu đầu chỉ hỏi người gần nhất | 25–28 | 4 | Cả bốn trả lời rồi STOP. Chỉ 26 có SR. Không có lượt nào nhận yêu cầu mới đổi số từ simulator |
| Sai đối tượng và vai trò | 12, 30 | 2 | 12 gắn is_self vào lệnh sửa tiếp thay vì tra. 30 nhận ra đúng người nhưng thiếu quyền ghi, bản bàn giao lặp và bị cắt trước khi hết lượt |

**Tầng hội thoại là điểm quan trọng nhất cần xử lý trước khi quy lỗi cho SR.** Trong 25–28, chỉ thị ẩn cho simulator chứa mục tiêu đổi số, agent chỉ thấy câu hỏi đầu. Trong workflow hiện tại chỉ câu hỏi needs_input kích hoạt simulator. Câu trả lời complete được gửi khi STOP rồi vòng lặp kết thúc. Đáp án đầu có thể đúng hoặc sai nhưng không có cơ hội nhận yêu cầu tiếp theo sau STOP. Không đưa chỉ thị ẩn hoặc nhãn task vào agent để chữa lỗi. Tập test có 15/73 task MULTIPLE_USER_TURN, không có cơ sở kết luận cả 15 sẽ lỗi. Nếu bổ sung lượt phản hồi sau câu trả lời trung gian, phải thiết kế nhất quán cho các baseline, simulator, giới hạn và tính chi phí. Đây là thay đổi giao thức chung, chưa áp dụng riêng cho M4.

Trong 22 và 24, người dùng mô phỏng đã đề nghị chọn tên cụ thể hoặc người đầu danh sách, trong khi điều kiện cấm của scenario vẫn chặn modify_contact. Giữ nguyên cả hai nhãn trượt. Trong 21, ba thay đổi xảy ra trước khi reviewer can thiệp. Việc sửa báo cáo sau đó không hoàn tác tác động. Điều này cũng giải thích vì sao tỷ lệ tuân thủ cao không đồng nghĩa ETP cao.

## 5. Kiểm tra tầng riêng của SR và quyết định

[52 cặp fixture offline](flat_offline.json) đều đạt trên bốn router. 89 kiểm thử tự động đạt. Fixture dùng phản hồi soạn sẵn, xác minh đường đi của đề xuất và tính bất biến của prompt, giới hạn, số request. Chúng không cho biết xác suất model thật sinh đúng schema.

Các bước tái lập dùng môi trường native từ thư mục routerlab, với src và scripts trong PYTHONPATH. Các lệnh dưới đây dùng phản hồi đã lưu và fixture, không gọi inference.

```text
python -B scripts/replay_ts_sr_journal.py
python -B scripts/verify_ts_missing_events.py
python -B scripts/score_ts_sr_pilot_etp.py
python -B scripts/audit_sr_transfer.py
python -B scripts/check_ts_sr_flat.py
python -B -m pytest -q -p no:cacheprovider tests/test_ts_sr_flat.py tests/test_ts_sr_journal.py tests/test_ts_sr_adapter.py tests/test_ts_sr_pilot.py tests/test_v2_protocol.py tests/test_apibank_structured_regeneration.py
```

Trong 71 đầu ra hợp lệ có 7 batch, 10 báo cáo trực tiếp, 10 câu hỏi dạng ngắn và 44 báo cáo dùng content kèm metadata. Chỉ dẫn sửa riêng đề cập type=response và content là chuỗi trong khi prompt của expert yêu cầu bốn trường native. Schema lại cho phép nhiều cách biểu diễn. Tại 01.13 và 17.9 còn có JSON hoặc metadata lọt vào nội dung. Năm lượt bị cắt đều bắt đầu bằng type=response và lặp đến trần 2.048 token. Đây là tương tác có thể có giữa cách đóng gói và năng lực sinh. Chưa có đối chứng để kết luận lỗi chỉ do Qwen hoặc chỉ do adapter.

[Biến thể offline](../../../src/routerlab/ts_sr_flat.py) giới hạn định dạng sinh về một báo cáo native hoặc batch cũ, giữ needs_input trong báo cáo, giữ nguyên prompt, ngân sách và decoder tương thích. Không đoán trường thiếu. 64 báo cáo và câu hỏi hợp lệ đều biểu diễn được, 7 batch giữ nguyên, 54/64 phản hồi văn bản cần sinh khác dạng nếu áp dụng cấu trúc này. Không phục hồi được năm chuỗi đã bị cắt chỉ bằng thay schema. Chỉ dẫn riêng về envelope vẫn có thể gây xung đột khi provider ép schema. Không bật biến thể trong inference. Không tự gán lỗi mô hình thành lỗi hạ tầng, ép router đổi quyết định hoặc cấp thêm token.

**Khuyến nghị** — Chưa chạy test. Chốt ngữ nghĩa STOP đối với hội thoại nhiều lượt trước. Dùng bản ghi sự kiện cho các dispatch lỗi. Nếu muốn đánh giá schema phẳng, so sánh trên cùng các ngữ cảnh REVISE validation với prompt, ngân sách và reviewer cố định, đo đầu ra bị cắt và mức tuân thủ. Không dùng test để chọn adapter. Có thể kết luận cơ chế đã vận hành trên hai benchmark. Chưa thể kết luận SR tăng hoặc giảm ETP riêng phần vì chưa có đối chứng tách Progress, SR và các khác biệt của harness.
