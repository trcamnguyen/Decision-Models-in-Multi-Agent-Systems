# Kế hoạch kiểm chứng biên hội thoại ToolSandbox

## Điều kiện để sửa

Dùng bản ToolSandbox đã pin tại c8571d7854316d2e1c5f288e59fe1e34e53f6dd1. [Scenario.play](https://github.com/apple/ToolSandbox/blob/c8571d7854316d2e1c5f288e59fe1e34e53f6dd1/tool_sandbox/common/scenario.py) chuyển quyền cho bên nhận tin tiếp theo trong khi hội thoại còn hoạt động. [Tool của user](https://github.com/apple/ToolSandbox/blob/c8571d7854316d2e1c5f288e59fe1e34e53f6dd1/tool_sandbox/tools/user_tools.py) có end_conversation. [Kịch bản nhiều lượt](https://github.com/apple/ToolSandbox/blob/c8571d7854316d2e1c5f288e59fe1e34e53f6dd1/tool_sandbox/scenarios/multiple_user_turn_scenarios.py) tách mục tiêu riêng của user và phát ngôn đầu tiên. Đã đọc mã tại bản cài native. Không dùng tên scenario hay nhóm nhiệm vụ làm điều kiện khi chạy.

Trong pilot 25–28, thông tin thay đổi số chưa có trong đối thoại, trạng thái router hay request expert. Chỉ dẫn riêng của user có yêu cầu này. Trả lời tra cứu xong rồi STOP sẽ kết thúc luôn. Trong 29–32, agent hỏi làm rõ nên simulator cung cấp yêu cầu đổi số. Không sửa trường hợp agent đã được cho đủ dữ liệu nhưng lựa chọn sai. Phạm vi là khôi phục quyền phản hồi của user sau khi nhận một tin nhắn.

## Trình tự triển khai

1. Giữ nguyên mã khóa v1, v2, SR v2.1, protocol và các kết quả cũ. Tách một adapter thử nghiệm chỉ chạy offline cho Single, Fixed, Random, M1–M4 dùng chung dispatcher. Không bật mặc định.
2. Giữ STOP là quyết định phát câu trả lời của hệ ở lượt hiện tại. Chỉ gửi phản hồi cho simulator sau khi thực sự giao tin. Simulator tiếp tục nhận đúng prompt riêng, công cụ duy nhất là end_conversation của user. Không dùng LLM judge, đoán ý từ từ khóa hay hỏi trực tiếp gold. Không gọi hai lần nếu đã hỏi làm rõ.
3. Nếu user kết thúc, đóng cuộc hội thoại. Nếu user gửi văn bản, đưa đúng văn bản vào lịch sử, vô hiệu phản hồi đã gửi và quay lại policy gốc. Không tự chọn expert, không đưa nội dung chỉ thị riêng cho router. Không tiếp tục sau STOP không có lời nhắn, timeout, lỗi, hoặc hết lượt thực thi.
4. Giữ một môi trường, cùng lịch sử và bộ đếm, hạn 12 dispatch, 16 tool call, 7 tool call mỗi dispatch, 600 giây và giới hạn token gốc. Tách usage simulator, lưu chi phí thực, không cấp thêm lượt sửa. Không gọi scorer giữa chừng. Giữ lỗi simulator riêng và không xem văn bản trống hay lời cảm ơn là lệnh đóng.
5. Kiểm thử offline với phản hồi cố định, bao gồm kết thúc ngay, nhận lượt mới sau câu trả lời, hỏi làm rõ, STOP sớm, thiếu ngân sách, tool sai/không hợp lệ, không lộ chỉ thị riêng, không ghi trùng và tích hợp cùng SR. Kiểm tra tính nguyên vẹn của khóa cũ. Không tính điểm fixture vào kết quả.
6. Trước mọi lần chạy thật, đánh giá ảnh hưởng đến quy trình so sánh. Mọi cấu hình so trực tiếp phải dùng chung phiên bản giao thức. Magentic-One và SkillOrchestra dùng bridge riêng nên cần kiểm tra tương thích riêng trước khi gộp. Không dùng pilot lịch sử và test khác giao thức để quy kết tác dụng của SR.

## Phạm vi nghiên cứu

Đây là thay đổi giao tiếp môi trường. Không tính thành đóng góp mới của LiteMAS. Tách riêng khỏi việc chọn schema SR. API-Bank ETP hiện cung cấp ngữ cảnh và yêu cầu ban đầu, không có tác nhân người dùng phát tiếp sau Finish. Không bổ sung vòng hỏi mô phỏng vào API-Bank.

## Phân biệt lỗi thiếu dữ liệu và lỗi sử dụng dữ liệu

| Nhóm pilot | Hệ nhận được gì? | Có nên can thiệp? |
|---|---|---|
| 25–28 | Câu hỏi đầu chỉ yêu cầu xác định người vừa liên hệ. Cả bốn lượt đi tới reply_ready và STOP, không có user reply, số mới vắng mặt trong các request gốc của agent. | Cho người dùng quyền phản hồi sau khi đã nhận câu trả lời. Không hướng dẫn phải đổi số. |
| 29–32 | Bốn lượt đều hỏi làm rõ và nhận số mới. Có lượt chọn sai quyền ghi hoặc không hoàn thành. | Giữ quyết định của mô hình. |
| 28 riêng | Trả lời Tomas Haake dù đối thoại gần nhất liên quan Homer S. | Giữ lỗi định danh ngay cả khi đã khôi phục được kênh hội thoại. |

Ở 25–28, chủ động hỏi làm rõ ngay từ đầu vẫn có thể mở kênh simulator. Nhưng agent không có căn cứ từ câu hỏi đã thấy để biết còn một yêu cầu ghi đang chờ. Không ép nó phải hỏi thêm. Chỉ simulator biết mục tiêu riêng qua [hướng dẫn gốc](https://github.com/apple/ToolSandbox/blob/c8571d7854316d2e1c5f288e59fe1e34e53f6dd1/tool_sandbox/scenarios/user_simulator_few_shot_examples.py).

## Phân biệt biểu diễn với phương pháp

[Agent gốc của ToolSandbox](https://github.com/apple/ToolSandbox/blob/c8571d7854316d2e1c5f288e59fe1e34e53f6dd1/tool_sandbox/roles/openai_api_agent.py) có thể gửi nội dung cho user hoặc gọi công cụ. Bộ bốn trường status, message_to_user, evidence_event_ids, blocked_tool là báo cáo nội bộ RouterLab. Từ “native” trong tài liệu adapter chỉ định dạng nội bộ mà parser của dispatcher đang dùng. ToolSandbox không bắt buộc các trường này hoặc nhiều cách mã hóa một báo cáo.

Trong v2.1, decoder tương thích lịch sử và schema dùng để sinh có phạm vi khác nhau. 44 báo cáo dùng content kèm metadata, 10 báo cáo trực tiếp, 10 câu hỏi ngắn và 7 batch đều giải mã được. Năm phản hồi bị cắt bắt đầu với type=response. Dữ liệu này không xác định nguyên nhân sinh lặp. Nên giữ bộ đọc tương thích khi replay và chỉ thử một biểu diễn báo cáo khi sinh mới. Phiên bản phẳng giữ nguyên chỉ dẫn riêng về envelope nên còn rủi ro mâu thuẫn với schema, chưa được coi là phiên bản chính thức.

SR cần cùng expert nhận bản nháp bị từ chối và feedback, tạo lại trọn đề xuất theo các lựa chọn được phép, ánh xạ không bịa dữ liệu rồi sàng lọc lại. Giảm số định dạng không làm mất cơ chế này. Cần phân biệt với lần sinh bình thường cũng dùng JSON. Không quy tác động riêng cho SR dựa vào tính hợp lệ của schema.

## Hai nghĩa của STOP

Trong [API-Bank](../src/routerlab/apibank/workflow.py), nếu còn ngân sách sau PASS hoặc ACCEPT thì next_action có thể đổi expert hoặc STOP để chốt một đề xuất. [Vòng ngoài](../src/routerlab/apibank/etp30.py) mới thực thi nó. Finish mới là hành động trả lời cuối. Ví dụ L1-180 của Jev có ba lượt sinh còn lại ngay sau PASS trên bản bị cắt. Router chọn proposer thêm lần nữa rồi mới STOP. Đây là luồng sẵn có, không có retry miễn phí.

Trong [ToolSandbox](../src/routerlab/litemas_v2/toolsandbox.py), PASS hoặc ACCEPT giao đề xuất cho dispatcher. Với bản hợp lệ, expert có thể tiếp tục gọi công cụ trong dispatch và router quyết định sau dispatch. Với bản SR không thể giải mã, controller ném InvalidRepair trước khi quay lại router. Không tự thêm next_action hoặc đổi PASS thành ESCALATE. Bản thử nghiệm chỉ thay biên hội thoại sau khi thông điệp đã được giao.

## Các giới hạn khi áp dụng

- [Adapter offline](../src/routerlab/ts_user_turn.py) chỉ hỗ trợ các cấu hình dùng chung dispatcher current_state_v3. Dùng một tiến trình cho mỗi episode. Không thay đổi router, prompt, schema SR, scorer và dữ liệu đã khóa. Duy trì thêm lượt simulator có thể tăng chi phí và thời gian dù không nâng hạn mức. Các sự kiện end_conversation là điều khiển của user, không được tính thành thao tác của agent.
- Fixed trong cấu hình hiện hành hết chuỗi vai trò thì luôn STOP. Adapter không tự khởi động lại chuỗi. Nếu có user turn mới sau STOP, Fixed có thể vẫn không tiến hành thêm việc gì. Đây là tính chất của policy. Cần kiểm tra tương thích trước khi so sánh trên diện rộng.
- Đây là phép thử giới hạn với ngân sách RouterLab, không khẳng định đã sao chép toàn bộ Scenario.play. Không thay thế giới hạn hiện có bằng số lượt hội thoại của upstream. Không tự diễn giải “cảm ơn” là lệnh kết thúc. Nếu simulator không dùng end_conversation đúng, cần ghi nhận riêng khi đánh giá.

## Kết quả kiểm thử

108 kiểm thử tự động đạt, gồm 19 ca mới. [Tám thử nghiệm tích hợp](../reports/toolsandbox_sr_v21/pilot/user_turn_offline.json) dùng môi trường ToolSandbox thật. Phát lại các phản hồi đã lưu của episode 25–28 theo thứ tự, sau đó dùng phản hồi giả lập ở phần phát sinh thêm. Không kiểm chứng request khớp từng byte trong lần thử này. Dữ liệu thời gian ở môi trường dựng lại có thể khác. Các ca này kiểm tra truyền tin, không phải dự đoán hiệu quả hay ETP sau sửa.

| Router | Số phản hồi cũ | User kết thúc ngay, dispatch / tool | User có yêu cầu mới, dispatch / tool |
|---|---:|---:|---:|
| Gemini | 19 | 1 / 6 | 2 / 7 |
| DeepSeek | 17 | 1 / 5 | 2 / 6 |
| Jev | 16 | 1 / 5 | 2 / 6 |
| Nemotron | 18 | 1 / 6 | 2 / 7 |

Trong nhánh thứ hai, phần giả lập cố ý gửi một yêu cầu tiếp theo và agent thực hiện một lần đọc. Không có giả định agent thật sẽ xử lý đúng yêu cầu ghi. Không gán lại nhãn cho 25–28. Kiểm tra số mới không có trong request của agent trước lượt user và có trong lượt sau, giữ số lần SR của đoạn đã lưu, chặn mạng ngoài và kiểm tra ledger, token simulator. V1 khớp 59 tệp, v2 khớp 82 tệp có trong khóa.

Tái lập từ routerlab với môi trường native, thêm src và scripts vào PYTHONPATH. [Chương trình tích hợp](../scripts/check_ts_user_turn.py) và [kiểm thử riêng](../tests/test_ts_user_turn.py) chạy offline.

```text
python -B scripts/check_ts_user_turn.py
python -B -m pytest -q -p no:cacheprovider tests/test_ts_user_turn.py tests/test_ts_sr_flat.py tests/test_ts_sr_journal.py tests/test_ts_sr_adapter.py tests/test_ts_sr_pilot.py tests/test_v2_protocol.py tests/test_apibank_structured_regeneration.py
```
