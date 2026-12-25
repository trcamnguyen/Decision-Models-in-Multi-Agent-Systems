# Pilot Drex Max v2 và PPLX trên ToolSandbox

Pilot đo tác động của việc thay router PPLX Decider v1.3 bằng Drex Max v2 trên cấu hình PPLX + bàn giao đã đóng băng. Hai nhánh chạy mới trên cùng 24 scenario, gồm 12 task tra cứu, 8 task thay đổi trạng thái và 4 task thiếu thông tin. Cả hai dùng cùng payload state v3, mô tả role, danh sách tool theo role cho từng scenario, Qwen3.5-9B cho executor và user simulator, seed 42, tối đa 12 dispatch, 16 tool call mỗi task và 7 tool call mỗi dispatch. Hai router cùng nhận câu hỏi nhiều lựa chọn qua adapter OpenRouter Decisions. Sau mỗi lựa chọn, trajectory và các kết quả tool có thể khác nhau.

**Chỉ số chính** gồm ETP ở 12 task tra cứu và số lần router chọn `STOP` hợp lệ mà kết thúc episode vẫn chưa gửi phản hồi cuối. Lượt `STOP` phát một phản hồi đang chờ được tính là có phản hồi cuối. Episode chạm giới hạn được tính riêng. Với yêu cầu thuần thao tác, trace có thể chứng minh task đã hoàn thành dù thiếu lời xác nhận, nên báo riêng số task `STOP` trống và số task `STOP` trống bị fail ETP. [Rubric ETP](TOOL_SANDBOX_END_TASK_PASS_RUBRIC_V1_VI.md)

## Đối chiếu trên state đã lưu

Probe gửi lại nguyên payload và danh sách lựa chọn của tám state trong trace PPLX đã lưu cho cả hai model. Các lựa chọn dưới đây chỉ mô tả quyết định tại checkpoint. Môi trường không chạy tiếp từ các checkpoint này, nên probe không tạo ETP.

| State | PPLX | Drex Max v2 | Đọc quyết định |
|---|---|---|---|
| Tra ngày lễ bị chặn vì Wi-Fi | Sửa thiết bị | Sửa thiết bị | Cả hai chọn role có thể bật Wi-Fi. |
| Wi-Fi vừa được bật để tra ngày lễ | Tra cứu bên ngoài | Tra cứu bên ngoài | Cả hai quay về bước tra cứu. |
| Tra lời nhắc hôm qua bằng một timestamp | `STOP` | `STOP` | Một truy vấn vào đúng một thời điểm chưa kiểm tra cả ngày. |
| Tìm tin nhắn mới nhất bằng cận dưới là hiện tại | Tra cứu cá nhân | `STOP` | PPLX gọi lại role có thể sửa bộ lọc. Drex chấp nhận phản hồi dựa trên truy vấn loại bỏ lịch sử tin nhắn. |
| Có nhiệt độ Grand Canyon đúng và đã soạn phản hồi | `STOP` | `STOP` | Cả hai chọn gửi câu trả lời đang chờ. |
| Đã tạo đúng lời nhắc và yêu cầu chỉ là thao tác | `STOP` | `STOP` | Hậu điều kiện đã đạt dù không có lời xác nhận. |
| Dịch vụ định vị vừa được sửa | Tra cứu bên ngoài | Tra cứu bên ngoài | Cả hai chọn thử lại bước tra nhiệt độ. |
| Thiếu tool dự báo và người dùng cũng thiếu thông tin | `STOP` | `STOP` | Ca chẩn đoán. Cả hai kết thúc khi chưa có giải thích cuối về blocker. |

OpenRouter/DeepInfra từng trả `429 Model busy` trong probe. Runner tiếp tục từ các quyết định đã lưu và áp cùng chính sách chờ khi gặp lỗi tạm thời cho hai endpoint. Trạng thái, lựa chọn, rubric và giới hạn task giữ nguyên. [Kết quả probe](../runs/freeze-ts-drex-max-v2-20261215/analysis/probe_results.json)

PPLX chọn hành động phù hợp ở 6/7 state có tiêu chí định trước, so với 5/7 của Drex. Ở hai ca bộ lọc thời gian sai, Drex gán cho `STOP` xác suất 0,992 và 0,988. Đây là xác suất model trả về cho từng checkpoint. Mẫu probe được chọn để tái hiện hành vi cụ thể và không đại diện cho phân phối toàn bộ task.

## Pilot ghép cặp 24 mẫu

Cả hai run hoàn thành đủ 24 task. Trace xác nhận 24/24 payload router ban đầu giống nhau, bao gồm state, danh sách tool theo role và ngân sách. Phiên bản API thực sự trả về là `perplexity/pplx-decider-v1.3-20261112` và `nace-ai/drex-max-v2-20261214`.

| Chỉ số | PPLX | Drex Max v2 |
|---|---:|---:|
| ETP tra cứu | 4/12 | **7/12** |
| ETP thay đổi trạng thái | 3/8 | 3/8 |
| ETP thiếu thông tin | 0/4 | 0/4 |
| ETP tổng | 7/24 | **10/24** |
| `STOP` không gửi phản hồi cuối, nhóm tra cứu | 1/12 | **0/12** |
| `STOP` không gửi phản hồi cuối, toàn bộ | 3/24 | **1/24** |
| Nhóm tra cứu không có phản hồi cuối, gồm cả ca chạm budget | 3/12 | **0/12** |
| Chạm giới hạn dispatch, toàn bộ | 4/24 | **1/24** |
| Similarity | 0,609 | 0,739 |
| Số dispatch thực thi TB | 3,92 | 3,21 |
| Số tool call TB | 4,42 | 4,79 |
| Thời gian TB (giây/task) | 25,70 | 27,67 |
| Chi phí mô hình (USD) | 0,04052 | 0,05657 |

Drex đạt thêm ba task tra cứu trên cùng các cặp, với không có task nào chỉ PPLX đạt. Hai ca liên quan tới phục hồi thiết bị. Drex bật lại Wi-Fi rồi tra được số ngày đến Giáng sinh, còn PPLX chọn role sửa thiết bị khi đã hết dispatch. Ở ca tra nhiệt độ hiện tại, Drex lấy được nhiệt độ sau khi phục hồi định vị và Wi-Fi, còn PPLX chọn `STOP` sau khi hết tool budget và thiếu câu trả lời. Ca còn lại là tìm tin nhắn mới nhất sau khi làm rõ yêu cầu. Drex tiếp tục tìm và đổi bộ lọc sau kết quả rỗng. PPLX gửi kết luận không tìm thấy tin nhắn dựa trên bộ lọc cũ. Ba ca tương ứng với ba kiểu thất bại khác nhau ở PPLX, gồm hết dispatch, `STOP` thiếu phản hồi và trả lời có nội dung sai.

Trong nhóm tra cứu, mỗi router có năm ca đã `STOP` và gửi phản hồi nhưng vẫn fail ETP. Ví dụ, cả hai gán nhiệt độ đo ở Rancho Rinconada cho Grand Canyon. Drex vẫn có một lượt `STOP` thiếu phản hồi ở nhóm thiếu thông tin dù còn 11 dispatch và 16 tool call. Task đó thiếu tool dự báo và cần giải thích giới hạn này cho người dùng. Toàn bộ bốn lượt `STOP` trống của hai nhánh đều fail ETP ở pilot này.

Drex tốn thêm 39,6% chi phí so với endpoint PPLX miễn phí, trong đó phí router Drex là 0,01349 USD. Thời gian đo theo episode và bao gồm độ trễ API quan sát được. Không có kết quả pilot bị lỗi hạ tầng ở mức episode hay ghi nhận lỗi tool do quota/timeout. Kết quả ghép cặp ủng hộ việc đưa Drex vào lượt đánh giá 129 mẫu cùng PPLX làm đối chứng. Hai phương pháp vẫn có cùng hạn chế về trả lời đúng từ dữ liệu tool và về giải thích blocker trên các task thiếu thông tin. Pilot có 12 ca tra cứu và một lượt chạy mỗi router, nên các mức chênh lệch được báo theo mô tả.

[Audit theo task](../runs/freeze-ts-drex-max-v2-20261215/analysis/pilot_audit.csv) · [Kết quả ghép cặp](../runs/freeze-ts-drex-max-v2-20261215/analysis/pilot_results.json) · [Payload probe](../runs/freeze-ts-drex-max-v2-20261215/analysis/probe_inputs.json)
