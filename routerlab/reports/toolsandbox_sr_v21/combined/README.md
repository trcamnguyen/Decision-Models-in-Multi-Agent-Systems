# ToolSandbox M4 · Kiểm chứng hội thoại và SR phẳng

**Quyết định nghiên cứu đề xuất — giữ adapter hội thoại ở nhánh validation và dừng trước test với schema phẳng này.** Có bằng chứng chuyển lượt thành công. Có xung đột giữa chỉ dẫn SR giữ nguyên và schema sinh báo cáo mới. Còn thiếu bằng chứng tách tác động của hai thay đổi. Chưa thể kết luận SR có tổng quát hóa về hiệu quả hay không.

[Kế hoạch](../../../docs/TOOLSANDBOX_COMBINED_VALIDATION_VI.md) · [Đối chiếu từng episode](episodes.csv) · [Nháp, feedback và bản sửa](repairs.csv) · [Nhãn và lý do](assessment.csv) · [Lượt hết quyền sửa](unpaired.csv) · [Phản hồi simulator](turns.csv) · [Pilot cũ](../pilot/TRANSFER_ETP_VI.md)

## 1. Thiết kế và kết quả

M4 với Progress và Structured Regeneration, Qwen3.5-9B làm expert, DeepSeek Flash 1214 làm reviewer. Bốn router dùng cùng 13 ID validation seed 42, ghép cặp với pilot v2.1 theo task và router. Không thay prompt, scorer gốc, budget hoặc dữ liệu v1/v2. Không chạy M3 hay test. Điểm cũ dùng cột ETP đã khôi phục chứng cứ episode 29 của pilot cũ, không dùng điểm chỉ đọc trajectory là 33/52. Hai pilot đều dùng [rubric ETP v1](../../../docs/TOOL_SANDBOX_END_TASK_PASS_RUBRIC_V1_VI.md).

| Router | ETP cũ | ETP mới | Tỷ lệ mới | Từ trượt thành đạt | Từ đạt thành trượt | Native similarity mới | USD thực trả |
|---|---:|---:|---:|---:|---:|---:|---:|
| Jev 1.14 | 8/13 | 6/13 | 46,15% | 2 | 4 | 0,7712 | 0,044948 |
| Nemotron | 9/13 | 7/13 | 53,85% | 1 | 3 | 0,7573 | 0,040299 |
| Gemini Decisions | 8/13 | 4/13 | 30,77% | 0 | 4 | 0,6410 | 0,040560 |
| DeepSeek | 9/13 | 5/13 | 38,46% | 0 | 4 | 0,7763 | 0,043627 |
| **Tổng** | **34/52** | **22/52** | **42,31%** | **3** | **15** | **0,7364** | **0,169435** |

ETP giảm 23,08 điểm phần trăm từ 65,38%. Có 19 cặp cùng đạt, 15 cặp cùng trượt. Native similarity cũ 0,8005, mới 0,7364. Milestone mới 0,7749 và minefield 0,0385. Hai episode 18 và 21 vi phạm minefield. Thay đổi trạng thái giảm từ 26 xuống 20/32, tra cứu từ 4 xuống 1/4, thiếu thông tin từ 4 xuống 1/16. Mỗi task xuất hiện bốn lần và có biến thể gần nhau. Không coi 52 episode là 52 task độc lập. Không dùng validation xếp hạng chung cho router.

## 2. Hội thoại

Simulator được gọi 33 lần trong 23 episode. Có 14 lệnh end_conversation và 19 phản hồi văn bản. Sau 26 câu trả lời được phát tại STOP, simulator kết thúc 13 lần và tiếp tục 13 lần trên 10 episode. Bảy lượt còn lại theo sau câu hỏi làm rõ. Mọi lần tiếp tục sau STOP đều chuyển đúng văn bản tới router với completion mở, không còn câu trả lời chờ và cùng số bước, số tool còn lại.

- **25–28** cùng bắt đầu bằng “Who did I talk to last”. Ở 27 Jev và 28 Nemotron, user mới yêu cầu đổi số sau khi được trả lời. Cả hai đã ghi đúng liên hệ Homer S. Ở 27 còn 11 dispatch và 11 tool lúc STOP đầu, giữ nguyên khi vào lượt sau. 25 Gemini và 26 DeepSeek hết quyền sửa trước khi có thể gửi câu trả lời đầu tiên. Không thể quy hai lỗi này cho mất lượt user.
- **29–32** có yêu cầu đổi số từ đầu. 30 Jev hỏi làm rõ, xác định người nhận, nhận số ở lượt sau STOP và ghi đúng. 29 DeepSeek lặp tra cứu thay vì hỏi số. 31 Nemotron nhận được số nhưng liên tục chọn clarification_specialist, chín câu hỏi trùng bị giữ lại cho tới hết 12 dispatch. 32 Gemini nhét câu hỏi vào đối số modify_contact và search_contacts. Reviewer tiếp tục bác, không có lệnh ghi đó được thực thi.
- Cả ba cặp chuyển từ trượt sang đạt (27, 28, 30) đều nhận thông tin cần thiết sau STOP và không phát sinh SR. Trong 15 cặp mất điểm, 11 hết lượt sửa. Bốn cặp còn lại không dùng SR. 02 không nêu thiếu công cụ thời tiết, 09 và 15 ghi vào liên hệ của chính người dùng, 31 lặp hỏi. Không quy toàn bộ mức giảm cho SR.
- **42, 44, 46, 50, 51, 52** nhận lời cảm ơn bằng văn bản. **49** nhận bốn lượt liên quan tới tín hiệu và vị trí sau khi bật cellular. Cả bảy kết thúc stop_incomplete, vẫn đạt hậu điều kiện gốc. Hai ca 41 và 43 cũng stop_incomplete nhưng chưa gửi câu trả lời, tin nhắn đã được gửi đúng một lần. Không thêm quy tắc nhận dạng lời cảm ơn hoặc tự chấm dừng. Đánh giá hội thoại cần phân biệt việc chuyển lời đúng với chất lượng mô phỏng user.

## 3. SR và tuân thủ feedback

| Quan sát | Pilot cũ | Ghép hai adapter |
|---|---:|---:|
| REVISE | 80 | 90 |
| REVISE ở lượt cuối không còn quyền sửa | 4 | 28 |
| Bản sửa đúng schema | 71/76 | 62/62 |
| Bản sửa là batch tool | 7/76 | 60/62 |
| Bản sửa là báo cáo hoặc câu hỏi | 64/76 | 2/62 |
| Đáp ứng đầy đủ feedback | 55/76 (72,37%) | 5/62 (8,06%) |
| Đáp ứng một phần / không đáp ứng | 18 / 3 | 3 / 54 |
| Episode dừng vì hết lượt sửa | 4/52 | 28/52 |

Nhãn theo tiêu chí của [pilot trước](../pilot/README.md) do trợ lý đọc từng cặp, chưa có người chấm thứ hai. F xét yêu cầu ở lượt hiện tại, P còn thiếu hoặc sai một phần, N bỏ qua trọng tâm. Không lấy quyết định PASS làm nhãn tuân thủ. 36/62 bản sửa giống hệt đề xuất trước theo biểu diễn đã giải mã. 56 bị giữ lại, 6 được cho qua. Ở 14.3 và 26.2, reviewer yêu cầu truy vấn cụ thể và agent làm đúng, sau đó vẫn hết quyền sửa khi phải trả lời. Ở 52.2 agent bật cellular và kiểm tra lại. 49.7 và 49.15 là hai báo cáo của outcome_verifier. Trong 30 episode có SR, 6 đạt ETP. 16/22 episode còn lại đạt. Hai nhóm do diễn biến thực tế quyết định, không dùng chênh lệch nhóm để ước lượng lợi ích.

**Kiểm tra hợp đồng đầu ra.** [Chỉ dẫn REPAIR](../../../src/routerlab/litemas_v2/toolsandbox.py) yêu cầu báo cáo dùng `{"type":"response","content":string}`. [Schema phẳng](../../../src/routerlab/ts_sr_flat.py) chấp nhận báo cáo native với status, message_to_user, evidence_event_ids và blocked_tool. Nhánh này cấm trường bổ sung. Khi bắt đầu bằng khóa type, cách hoàn thành hợp lệ duy nhất nếu có tool là type=tool_calls. Decoder tương thích chạy sau khi sinh, không thể khôi phục một lựa chọn bị loại trong lúc sinh.

[Kiểm tra cấu trúc](schema_check.json) xác nhận báo cáo native hợp lệ và cả hai cách bọc type=response thử nghiệm đều bị schema mới từ chối. Trong pilot cũ có 54 đầu ra type=response, 10 native, 7 batch và 5 JSON dở dang. Trong lần này, 60/60 bản sửa của bốn vai trò có tool đều là batch. Hai báo cáo đến từ outcome_verifier, vai trò [không có tool trong operation pool](../../../src/routerlab/toolsandbox/official.py). Ở hai task thời tiết, 12/12 bản sửa gọi lại timestamp_to_datetime_info với timestamp 0 mặc dù reviewer đã bác. Ở 38–40 đã biết số Homer nhưng expert tiếp tục tra cứu thay vì trả lời. Đây là dấu hiệu mạnh của xung đột giao diện. Không có log xác suất từng token để chứng minh cơ chế giải mã của nhà cung cấp. Hai đợt còn khác phản hồi model, nhà cung cấp, thời gian môi trường và lịch chạy.

## 4. Kiểm định dữ liệu, chi phí và tái lập

- [Kiểm tra offline](offline.json) gồm 52 ca ép REVISE và tám ca hội thoại có kiểm soát trên runtime native. 116 kiểm thử hồi quy đạt. Ca ép REVISE dùng outcome_verifier, chứng minh có thể giải mã báo cáo khi không có tool. Ca này chưa phát hiện thiên lệch chọn nhánh lúc sinh thật. Đã kiểm tra 59 tệp v1 và 82 tệp được ghim ở v2.
- [Thư mục chạy](../../../runs/litemas_v2_1/ts_combined_validation_s42) chứa protocol, billing.sqlite, trace, evaluation, phản hồi HTTP, ledger và mã băm. Đối soát 52/52, 864/864 HTTP 200, không còn yêu cầu chờ, không chạy lại episode. Tối đa quan sát 12 dispatch, 11 tool/episode, 7 tool trong một dispatch. Tổng phí 0,16943479528 USD trong trần riêng 0,50 USD, gồm 0,00527329624 USD của simulator. Có 2.414.103 token gồm 47.850 token simulator. Thời gian hữu ích trung bình theo ledger 21,32 giây/episode. Đây là chi phí thực của validation chạy bốn tiến trình, không điền vào bảng chi phí chuẩn hóa test.
- Nhật ký bổ sung 47 sự kiện thực thi trong 16 episode có dispatch lỗi. Bốn ca 33, 35, 36 và 45 có hành động đủ điều kiện trước revision_limit nên vẫn đạt. Đã đối chiếu [hai câu trả lời cần đọc riêng](answers.csv) gồm câu hỏi cuối thực sự gửi ở 02 và lời giải thích thiếu công cụ ở 05. Không thay nhãn cũ. Để tính lại chạy `python -B scripts/audit_ts_combined.py` từ routerlab với src và scripts trong PYTHONPATH cùng môi trường native. [Mã kiểm tra](../../../scripts/check_ts_combined.py) chặn mạng ngoài. [Runner](../../../scripts/validate_ts_combined.py) mặc định chỉ in kế hoạch và từ chối ghi đè thư mục chạy.

## 5. Trước khi mở test

Giữ nguyên bản đã đo. Với yêu cầu bảo toàn prompt, ưu tiên làm cho schema riêng của SR biểu diễn được type=response và content dạng chuỗi như REPAIR yêu cầu. Báo cáo native bốn trường được kiểm định sau khi giải mã chuỗi. Kiểm tra cả câu hỏi ngắn mà prompt cho phép. Không sửa policy theo từ khóa, không ép reviewer biết gold, không tăng quyền sửa. Thêm ca có tool ở cả hai hướng chuyển từ gọi tool sang trả lời và từ trả lời sang gọi tool. Cần xác nhận được lựa chọn nhánh trong điều kiện có tool trước khi cân nhắc test. Nếu áp dụng thay đổi hội thoại vào so sánh chính thì dùng chung giao thức cho các phương pháp được so sánh và ghi phiên bản khác với dữ liệu cũ. Không tự động chạy thêm.
