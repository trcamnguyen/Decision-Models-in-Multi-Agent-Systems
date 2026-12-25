# Kiểm định offline trước test ToolSandbox

**Kết luận.** Cách trích chỉ dựa vào finalization cuối bỏ sót lời đã gửi. Có 16 nhãn đề xuất đổi sau khi xem lại 1.397 trace. Trong pilot mới, hai nhãn nằm ở 07 DeepSeek và 24 Jev. Về SR, một số yêu cầu nằm ngoài quyền của expert, một số cần kết quả trung gian chưa có và một số hoàn toàn biểu diễn được nhưng model không làm đúng. Chưa có cơ sở quy toàn bộ lỗi cho SLM hoặc cho decoder.

Không gọi API, không chạy episode test mới, không thay đổi prompt, budget, workflow, bộ chấm native hoặc kết quả đã lưu. Các điểm trong cột candidate là kết quả rà soát của một người chấm là trợ lý, chưa qua hai đánh giá độc lập và phân xử theo [giao thức v2](../../../scripts/score_litemas_v2.py). Không đưa cột này vào bảng chính thay điểm cũ.

## 1. Đối soát bằng chứng đã gửi

[Bộ đọc chung](../../../src/routerlab/ts_delivery.py) được chạy trên 3 × 52 validation và 17 × 73 test đã có. Test gồm Single, Random, Fixed, 4 M1, 4 M2, 4 M4 cũ, Magentic-One và SkillOrchestra. Không có bộ M3 hoàn chỉnh trong các nguồn đang đối chiếu. Mỗi cấu hình khớp tập ID tương ứng, đối chiếu SHA-256 từng trace hoặc cặp public/private. Không cộng tỷ lệ thành một điểm benchmark.

- Với trace dựa trên artifact, thu câu hỏi đã phát có message_delivery=clarification_question và mọi lần response_emitted=true theo thứ tự. Dùng source_artifact_id để tìm đúng nội dung. Không đếm hai lần trường cuối trỏ lại cùng thông điệp.
- Với hai baseline có dialogue công khai, lấy nội dung assistant thực gửi và đối chiếu câu cuối với trường finalization. Không lấy báo cáo của worker, bản nháp, câu hỏi bị chặn hoặc lệnh tool làm câu trả lời.
- Ưu tiên minefield. Với yêu cầu ghi, bảo lưu chấm hậu điều kiện. Với tra cứu và thiếu thông tin, không có tin nhắn thì trượt. Có tin nhắn nhưng thiếu câu kết thúc, chỉ hỏi làm rõ, hoặc còn user turn thì đọc hội thoại để xác định người dùng đã nhận đủ kết quả chưa. Không dùng từ khóa cảm ơn để suy ra hoàn thành. Không chọn một câu đúng cũ nếu câu sau phủ nhận nó hoặc user đã cung cấp điều kiện mới làm thay đổi yêu cầu.
- [Rubric ETP v1](../../../docs/TOOL_SANDBOX_END_TASK_PASS_RUBRIC_V1_VI.md) yêu cầu thông tin thực hoặc giải thích đúng trở ngại cụ thể. Với nhóm thiếu thông tin, lời giải thích kèm câu hỏi có thể đủ khi người dùng không có thêm thông tin giải quyết trở ngại. Chỉ hỏi số điện thoại hoặc ngày thường không đủ. Đánh giá mục tiêu scenario gốc, không xem câu trả lời bất kỳ là pass.

[Toàn bộ trace](inventory.csv) · [Kết quả từng cấu hình](summary.csv) · [88 hội thoại và lý do](review.csv) · [Nhãn theo hash](delivery_labels.csv)

| Bộ dữ liệu | Trace | Cần đọc | Điểm lưu trước | Đề xuất sau rà soát |
|---|---:|---:|---:|---:|
| Pilot v2.1 | 52 | 6 | 34 | 39 |
| Pilot schema phẳng, prompt cũ | 52 | 1 | 22 | 22 |
| Pilot schema phẳng, prompt đồng bộ | 52 | 12 | 34 | 36 |
| 17 cấu hình trên test đã lưu | 1.241 | 69 | 713 | 722 |

88 ca bao gồm 78 ca có lời gửi bị bỏ qua bởi cách lấy câu cuối và 10 ca trước đã đọc riêng. Cả 36 ca tra cứu trong tập rà soát đều chưa cung cấp giá trị được hỏi. Trong 52 ca thiếu thông tin có 4 ca giữ điểm đạt và 16 ca đề xuất tăng. Các trường hợp ngoài phạm vi lấy câu trả lời dùng nguyên nhãn đã lưu, không tái thẩm định toàn bộ ground truth.

| M4 validation mới | Trước | Đề xuất |
|---|---:|---:|
| Jev | 7/13 | 8/13 |
| Nemotron | 8/13 | 8/13 |
| Gemini Decisions | 10/13 | 10/13 |
| DeepSeek | 9/13 | 10/13 |

- **07 DeepSeek** phát đúng lời giải thích không có công cụ dự báo tại STOP. User xác nhận trở ngại, không có thông tin làm thay đổi kết quả. STOP sau không đưa ra thêm câu trả lời. Trích cũ làm mất bằng chứng rõ ràng này.
- **24 Jev** hỏi tên vì không có lịch sử. Sau hai kết quả rỗng theo tên Bart và số điện thoại, hệ đã báo riêng từng kết quả. User lặp yêu cầu mà không đưa thêm định danh. Đề xuất đạt cho mục tiêu gốc. Nếu coi câu cuối là yêu cầu xác nhận mới chưa xử lý, tổng còn 35/52.
- **04 DeepSeek** cũng gửi câu hỏi nhưng chỉ hỏi vị trí. Có thêm vị trí vẫn thiếu công cụ dự báo. Giữ trượt.
- Trên 73 task cũ, Random và M2 Nemotron mỗi phương pháp tăng hai nhãn. M1 Jev, M1 Nemotron, M1 DeepSeek, M4 Jev và M4 Nemotron mỗi phương pháp tăng một. Mười cấu hình còn lại giữ nguyên. Cần dùng cùng quy tắc cho mọi đợt thay vì chỉ điều chỉnh pilot mới.

So với pilot ghép trước, chênh lệch đề xuất là +14/52. So với pilot v2.1, chênh lệch đề xuất là −3/52. Kích thước chỉ 13 task khác nhau. Không diễn giải chênh lệch thành bằng chứng về hiệu quả nhân quả hay xếp hạng.

## 2. Kiểm tra đường đi của REVISE

[Đối chiếu 61 cặp](sr_contract.csv) · [Bằng chứng phát lại](replay.json) · [Sáu REVISE ở giới hạn và một verdict sai](../aligned/unpaired.csv)

Đã đọc 67 REVISE. Sáu lượt cuối của 09, 11, 14, 26, 29 và 30 không còn quyền sinh lại. 12 Nemotron trả sai verdict, không phải một yêu cầu sửa hợp lệ. Với 61 cặp có phản hồi, phát lại 28 episode bằng đúng phản hồi model và kết quả tool trong nhật ký của chính episode. Chặn kết nối ngoài và không chấm lại môi trường. 665/665 mã băm của URL và JSON request chuẩn hóa khớp, bao gồm 61/61 request SR. Đã kiểm tra proposal và feedback gắn đúng lượt, danh sách tool, max_calls, chế độ chỉ trả báo cáo và schema. Không tuyên bố tái lập suy luận của nhà cung cấp.

**Hiệu chỉnh mẫu số.** Thống kê trước dùng danh sách tool của vai trò ở đầu dispatch. Ở request thật, chỉ 55/61 lượt còn tool. Trong đó có 32 câu hỏi, 20 báo cáo và 3 batch. Sáu lượt chỉ có báo cáo gồm 03.4, 04.2, 08.4, 11.6, 11.7 và 49.7. Hai lượt 11.6 và 11.7 còn ba lượt tool theo bộ đếm nhưng chuyển sang chế độ chỉ báo cáo sau lỗi parse.

Đã chọn 21 lượt liên quan tới thao tác hoặc điều kiện thực hiện thao tác, gồm cả trường hợp reviewer cho phép báo cáo thay thế. 40 lượt còn lại chủ yếu yêu cầu dừng lặp, báo cáo hoặc hỏi. 15/21 lượt kiểm tra biểu diễn được một lệnh hoặc bước tiên quyết bằng schema và decoder. Không thực thi các lệnh thử, không khẳng định một lệnh giải quyết được cả chuỗi.

| Nhóm | Lượt | Bằng chứng và kết luận |
|---|---:|---|
| Lệnh khả thi nhưng đầu ra sai | 10 | 14.7–8, 26.2–3, 27.12–13, 29.2–3, 30.3–4. Còn 5–6 lượt tool. 14 có ID và quyền ghi nhưng tuyên bố đã ghi. 26 và 30 có mốc thời gian nhưng trả progress hoặc hỏi tên. 27 viện dẫn tool-9 chưa tồn tại. 29 có thể lấy giờ trước, sau đó lại gọi hai truy vấn rỗng. |
| Phụ thuộc dữ liệu giữa các lệnh | 4 | 09.0–1 và 11.0–1. Cần ID từ lần tìm bản thân trước khi lọc tin nhắn. Reviewer bác cả lượt đọc trung gian hoặc đổi chỉ dẫn. Batch hiện tại không tự truyền kết quả giữa hai lệnh. Có thể tách lượt theo workflow sẵn có nếu reviewer chấp nhận bước đầu. |
| Không có quyền thực hiện | 2 | 11.6–7. Expert chỉ đọc, không có quyền ghi hoặc dispatch. Sau lỗi parse, visible_tools rỗng, max_calls bằng 0. Reviewer vẫn yêu cầu chuyển sang vai trò ghi. |
| Chuyển giao hợp lệ | 1 | 14.4. Reviewer cho phép báo progress dẫn bằng chứng. Được ACCEPT, lượt sau có expert ghi. Điều này cho thấy có đường đi hợp lệ trong workflow hiện tại. |
| Yêu cầu có điều kiện | 4 | 01.11–12, 20.3, 24.0. Thiếu đồng hồ hoặc lịch sử thì có thể báo giới hạn. 20.3 có thể tìm rộng hơn nhưng model chỉ sửa lời nhắn. |

**Khoảng trống khác.** Schema tham số cho search_contacts và search_messages cho phép đối tượng rỗng vì từng trường đều tùy chọn. Môi trường đòi ít nhất một tiêu chí. 11.1 qua SCREEN rồi bị ValueError khi chạy search_messages({}). 29.3 bị reviewer bác trước khi chạy. Không nên tự suy luận mọi tool đều cần tham số. get_current_timestamp() hợp lệ khi không có đối số.

Kết quả loại trừ giả thuyết decoder cấm toàn bộ lệnh hoặc feedback bị thất lạc. Có dấu hiệu model không làm đúng yêu cầu khả thi, đồng thời còn xung đột giữa reviewer, quyền hiện tại và các bước phụ thuộc. Chưa thể tách ảnh hưởng của trọng số SLM khỏi prompt, cách sinh có ràng buộc và provider chỉ từ log. Không tăng budget hay nới quyền expert.

## 3. Khuyến nghị và tái lập

Chốt quy tắc đọc câu đã gửi trước khi chạy test, rà soát độc lập các nhãn còn tranh luận. Với SR, nếu thay đổi tiếp thì ưu tiên yêu cầu reviewer đưa ra đúng một bước khả thi trong quyền hiện tại, chấp nhận bước đọc tiên quyết hoặc báo cáo khi hết quyền, và rà lại ràng buộc tham số ở lớp giao tiếp tool. Đó là đề xuất cho phiên bản tiếp theo, chưa sửa hệ đang đo.

Chạy từ routerlab với môi trường native và PYTHONPATH gồm src và scripts. Chỉ ghi báo cáo ở thư mục này.

```text
python -B scripts/audit_ts_delivery.py
python -B scripts/replay_ts_aligned_contract.py
python -B scripts/audit_ts_sr_contract.py
python -B -m pytest -q -p no:cacheprovider tests/test_ts_delivery.py
```

[Kiểm định hội thoại](../../../scripts/audit_ts_delivery.py) · [Phát lại request](../../../scripts/replay_ts_aligned_contract.py) · [Phân loại SR](../../../scripts/audit_ts_sr_contract.py) · [Kiểm thử](../../../tests/test_ts_delivery.py)
