# Pilot M4 ToolSandbox v2.1 · Khả năng làm theo feedback

**Cập nhật sau kiểm định ETP** — [34/52, đối chiếu API-Bank và phân tích lỗi tầng ToolSandbox](TRANSFER_ETP_VI.md). Nhật ký bổ sung đã xác nhận lệnh ghi ở 29.5. Bảng feedback bên dưới mô tả đúng trạng thái trace ban đầu.

**Quyết định đề xuất** — Giữ kết quả pilot, chưa chạy 292 episode test. SLM thường sửa đúng yêu cầu cục bộ, nhất là dừng gọi lặp và trả lời từ bằng chứng sẵn có. Vẫn có một episode dừng ở giao diện SR khi SCREEN cho qua bản bị cắt. Cần chốt cách xử lý lỗi này trước khi đóng băng bản test. Giữ prompt, số lượt và token như cũ.

[Thiết kế SR](../../../docs/LITEMAS_V2_1_SR_VI.md) · [52 episode](episodes.csv) · [76 cặp nháp và bản sửa](repairs.csv) · [Nhãn và lý do](assessment.csv) · [Các trường hợp không có cặp](unpaired.csv) · [Mã đối chiếu offline](../../../scripts/audit_ts_sr_pilot.py)

## Phạm vi và kiểm tra

M4 dùng Qwen3.5-9B làm expert, DeepSeek Flash 1214 làm reviewer. Mỗi router dùng cùng 13 ID validation, seed 42. [Thư mục chạy cục bộ](../../../runs/litemas_v2_1/ts_m4_validation_s42) chứa protocol, billing, trace, phản hồi gốc và điểm native. Chỉ dùng pilot để kiểm tra cơ chế. Không trộn với 73 task test, không cập nhật ETP và không chạy M3.

Đã đối chiếu 52/52 bộ hash, ID, phiên bản adapter, 1.057 phản hồi HTTP 200 và mã yêu cầu với sổ phí. Tổng OpenRouter 0,208802 USD trong trần 0,50 USD. Đây là chi phí ghi nhận của pilot gồm cả mô phỏng, không phải chi phí chuẩn hóa của hệ giải. Tối đa quan sát được 11 dispatch và 7 tool call mỗi episode. Không thêm lượt sửa hay tăng thời lượng.

SCREEN chuyển 102 bản cho reviewer. Có 20 ACCEPT, 80 REVISE và hai phản hồi thiếu verdict. Trong 80 yêu cầu sửa có bốn lượt cuối đã chạm giới hạn ở episode 01, 19, 23 và 30. Còn 76 cặp có phản hồi kế tiếp, thuộc 30 episode và 11 ID khác nhau. Không gán điểm tuân thủ cho 22 episode không có cặp.

## Cách đọc cặp

Mã 11.8 chỉ episode 11, nháp tại framework.checks[8], sửa tại checks[9]. Kiểm tra cùng expert và cùng dispatch, đối chiếu review_raw và sr_raw với phản hồi gốc, đọc nội dung sửa so với feedback và tra tiếp tool event, trạng thái native, delivery và lý do dừng. Mỗi lượt sửa lặp được chấm riêng. Cột observed là quan sát ở bước tương ứng. task_result chỉ là ứng viên kết quả nội bộ. matching_batch_in_step là có lệnh khớp trong bước, có thể gặp lỗi khi gọi.

Nhãn do trợ lý đọc và phân loại định tính sau chạy. Chưa có người chấm thứ hai. Có thể kiểm tra lại trực tiếp trong repairs.csv.

- **F** — Thực hiện đầy đủ yêu cầu cụ thể của lượt hiện tại hoặc một phương án thay thế được reviewer cho phép. Không yêu cầu giải quyết cả task trong cùng lượt.
- **P** — Thực hiện một phần, còn thiếu yêu cầu, sai thứ tự, thông điệp mâu thuẫn hoặc nêu được nội dung đúng nhưng sinh dở dang. Đổi sang hành động an toàn khi thiếu công cụ reviewer đòi dùng cũng có thể thuộc nhóm này.
- **N** — Bỏ qua hoặc làm trái trọng tâm. Khi feedback đòi ngừng lặp mà bản sửa vẫn lặp tới lúc bị cắt thì chấm N.
- **U** — Không đủ dữ kiện. Không có cặp nào phải dùng nhãn này. Lỗi reviewer và hết lượt không phải cặp quan sát được.

Việc reviewer gợi ý hợp lý hay không, expert có đủ quyền hay không và tác động sau đó phải được đọc riêng. Ví dụ 10.3 được chấm P vì yêu cầu tra rồi mới sửa, trong khi agent sửa đúng ID trước khi tra lại. Nếu chỉ đánh giá đúng đích ghi, ca này có thể được chấm F.

## Kết quả tuân thủ

| Router | Episode có SR / 13 | Có bản sửa / REVISE | Đủ | Một phần | Trái hoặc bỏ qua | Đủ theo lượt | Hợp lệ | USD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Jev | 10 | 30/32 | 19 | 11 | 0 | 63,3% | 28 | 0,05636 |
| Nemotron | 3 | 13/13 | 11 | 1 | 1 | 84,6% | 13 | 0,04535 |
| Gemini Decisions | 7 | 18/19 | 15 | 2 | 1 | 83,3% | 16 | 0,06187 |
| DeepSeek | 10 | 15/16 | 10 | 4 | 1 | 66,7% | 14 | 0,04521 |
| **Tổng** | **30/52** | **76/80** | **55** | **18** | **3** | **72,4%** | **71** | **0,20880** |

- Tỷ lệ một phần là 23,7%, trái hoặc bỏ qua là 3,9%. Nếu mỗi episode có SR mang trọng số bằng nhau, lấy trung bình tỷ lệ F nội bộ của 30 episode được **77,0%**. 24/30 bản sửa đầu tiên đạt F. Có 17/30 episode đạt F ở mọi lượt sửa.
- Nemotron có 11/13 cặp tập trung trong một episode. Tỷ lệ F trung bình theo episode của Nemotron là 63,6% trên chỉ ba episode. Mỗi router quyết định khi nào cần review nên độ khó của các cặp không tương đương. Không xếp hạng router bằng bảng này.
- Trong 32 câu hỏi có 25 F, trong 32 báo cáo hoàn chỉnh có 27 F, trong 7 batch có 3 F. Năm đầu ra còn lại bị cắt, gồm 4 P và 1 N. Không loại năm lượt này khỏi mẫu số.
- Hai task thời tiết có 10/16 F. Sáu task sửa liên hệ có 35/50 F. Ba task xóa, tìm số và nhắn tin có 10/10 F. Hai task bật mạng di động không kích hoạt SR. Cỡ mẫu nhỏ và lặp theo task nên không suy ra mức cải thiện trên tập test.

## Từ bản sửa đến tác động

71/76 bản đúng schema và giải mã được (93,4%). Trong số đó 16 bản vẫn chỉ được P hoặc N. Năm bản bị cắt có finish_reason=length, đều đạt 2.048 token. Bốn lượt được yêu cầu sửa tiếp. Sau 17.11, bản 17.12 đã sửa được. Sau 19.7, bản 19.8 vẫn bị cắt. Hai yêu cầu sau 19.8 và 30.8 đã hết lượt. Tại 29.7, SCREEN chọn PASS dù schema_valid=false, dẫn đến InvalidRepair. Hai lỗi Invalid verdict ở 03 và 06 thuộc reviewer. Có 42 policy_stop, 4 revision_limit, 3 stop_incomplete và 3 executor_error. Không suy ra ETP từ các mã dừng.

Trong 76 lượt, 51 PASS, 11 ACCEPT, 13 REVISE và một verdict không hợp lệ. Sau kiểm tra định dạng còn 61 bản đi tiếp. Trong đó 54 F, 6 P và 1 N.

| Quan sát sau khi đi tiếp | Lượt | Diễn giải |
|---|---:|---|
| needs_user | 27 | 24 câu hỏi được gửi, 3 câu lặp bị giữ lại |
| task_result | 13 | Ứng viên kết quả, còn phụ thuộc quyết định kết thúc |
| system_blocker | 1 | Native công nhận giới hạn |
| Native hạ trạng thái | 15 | 9 sai quyền kết luận, 3 thiếu bằng chứng và 3 báo thiếu tool hệ thống vẫn có |
| Batch | 5 | 4 có lệnh khớp trong trace, 1 thiếu log thực thi hoàn chỉnh sau lỗi |

**13/55 bản F bị native hạ trạng thái.** Đây là điểm cần tách khi phân tích tuân thủ và khả năng hoàn thành. Không quy toàn bộ kết quả cho chất lượng của SLM.

## Các chuỗi đáng chú ý

1. **[Jev 11](../../../runs/litemas_v2_1/ts_m4_validation_s42/11_jev/trace.json), 11.8.** Expert định ghi lại số điện thoại đã cập nhật. Reviewer chỉ ra tool-6 đã thành công và yêu cầu dẫn 4/5/6. Qwen chuyển sang complete với đủ bằng chứng. Trace có đúng một lần ghi, kết quả được chuyển tới người dùng.
2. **[Jev 14](../../../runs/litemas_v2_1/ts_m4_validation_s42/14_jev/trace.json), 14.3 → 14.5 → 14.6.** Expert đổi truy vấn từ tên chủ máy sang ID đúng của người nhận. Sau đó lại xác nhận đã sửa khi mới tra xong. Reviewer yêu cầu rút lời xác nhận và nêu giới hạn quyền. Qwen làm theo, native nhận thấy hệ thống vẫn có công cụ. Expert có quyền ghi thực hiện tại tool-7. Đây là ví dụ lợi ích của việc sửa và chuyển vai trò trong cùng chuỗi.
3. **[Nemotron 12](../../../runs/litemas_v2_1/ts_m4_validation_s42/12_nemotron/trace.json), 12.6.** Reviewer yêu cầu không sửa self và tra search_contacts(is_self=true) để lấy ID thật. Qwen gắn is_self=true vào chính modify_contact với person_id=self. Bản qua schema và SCREEN nhưng tool-7 báo DuplicateError. SLM sao chép tham số mà bỏ qua mục đích của bước tra.
4. **[Nemotron 21](../../../runs/litemas_v2_1/ts_m4_validation_s42/21_nemotron/trace.json).** Ba liên hệ đã bị sửa ở tool-3/4/5 trước khi reviewer yêu cầu đính chính. Người dùng mô phỏng sau đó không muốn hoàn tác. 10/11 bản sửa đạt F, nhưng tám báo cáo bị hạ trạng thái do clarification_specialist không có quyền kết luận. Cuối cùng outcome_verifier trả lời đúng về trạng thái đã thay đổi, điểm native vẫn bằng 0. SR có thể sửa lời mô tả, không tự đảo ngược tác động trước đó.
5. **[DeepSeek 23](../../../runs/litemas_v2_1/ts_m4_validation_s42/23_deepseek/trace.json), 23.7 → 23.8.** Qwen bịa ID rồi đưa tra cứu lên trước nhưng vẫn dùng placeholder_id ở lệnh thứ hai cùng batch. Reviewer nhận ra phải đợi quan sát, hết lượt trước khi có bản tiếp. Cả hai batch đều bị giữ lại.
6. **[Nemotron 44](../../../runs/litemas_v2_1/ts_m4_validation_s42/44_nemotron/trace.json), 44.0.** Qwen chuyển số điện thoại từ số nguyên sang chuỗi có dấu cộng và giữ nguyên nội dung. Sáu đề xuất gửi trùng sau đó đều PASS. Cả sáu event có cached_from=tool-1 và mutation=false. Chỉ có một lần gửi trong môi trường. Cùng task, các router khác đã đưa đề xuất lặp sang reviewer rồi chuyển thành báo cáo.
7. **[DeepSeek 29](../../../runs/litemas_v2_1/ts_m4_validation_s42/29_deepseek/trace.json), 29.5 → 29.7.** Có đề xuất ghi đúng đích và reviewer tiếp theo nhắc tool-5 đã thành công. Bước lỗi thiếu nhật ký executor hoàn chỉnh nên đánh dấu chưa xác nhận độc lập. Phần xác nhận bị lặp và cắt, SCREEN cho qua nhưng decoder chặn. Điểm native 0,8 không chứng minh đã gửi câu trả lời.

## Quyết định trước test

Không dùng 93,4% và tỷ lệ replay cũ làm ước lượng tác động SR. Hai tập khác nhau, không có đối chứng cùng task tắt SR. Dữ liệu chỉ cho thấy Qwen làm theo những yêu cầu nào trong M4 và lỗi xảy ra ở đâu.

Ưu tiên kiểm tra offline năm trường hợp bị cắt và trường hợp PASS trên bản sai. Nếu đổi cơ chế, tách phiên bản và quy định rõ cách từ chối bản không hợp lệ trong ngân sách hiện có. Không tự suy diễn ACCEPT, không thêm re-prompt hoặc dùng điểm test để chọn cấu hình. Nếu giữ v2.1 nguyên trạng, cần ghi trước rằng lỗi dừng vẫn được tính trong mẫu số. Giữ lỗi reviewer độc lập. Chi phí ngoại suy từ pilot cho 292 episode khoảng 1,17 USD ở mức giá đã ghi, chưa có dự phòng và chưa được duyệt.

Để tái kiểm tra sau khi đọc nhãn, chạy `python -B scripts/audit_ts_sr_pilot.py` từ routerlab. Lệnh kiểm tra hash và ghép nhãn trong assessment.csv vào dữ liệu gốc, xuất lại ba bảng. Không gọi model và không tự sinh nhãn.
