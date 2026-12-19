# Qwen3.5-2B có dùng phản hồi sau khi JEV chọn lại cùng expert?

Ngày 18/12/2026 · [Kế hoạch và tiêu chí chọn mẫu](TAU2_JEV_FEEDBACK_IMPLEMENTATION_VI.md) · [Chẩn đoán ban đầu](TAU2_JEV_LITEMAS_FEEDBACK_PLAN_VI.md) · Dữ liệu tổng hợp cục bộ (audit cục bộ)

**Kết luận từ phép thử ghép cặp.** Đã khôi phục đường truyền phản hồi. Expert thay đổi hành động ở 7/59 lượt nhận lại feedback và vẫn lặp lệnh ở 52 lượt. Chưa có lượt nào tạo ngay lệnh ghi khác. Một số phản hồi giúp expert hỏi lại đúng điểm mâu thuẫn. Chưa có bằng chứng thuyết phục rằng thay đổi này giúp hoàn thành nhiều task hơn.

## Đã sửa gì?

[Core](../src/routerlab/tau2_jev_litemas.py) lấy nháp, tác giả, phản hồi và vị trí lịch sử từ chính lượt ngay trước. Sau khi JEV chọn vai, nếu lượt trước đã hủy nháp và cùng tác giả quay lại trên cùng lịch sử thì đưa phản hồi vào prompt riêng. `withdrawal_of` truy về lượt hủy, `repair_of` vẫn dành cho sửa trực tiếp. Không tạo bộ nhớ mới. Giữ nguyên hai lượt sửa cục bộ, prompt sửa, quyền đổi vai và STOP. Không đổi backbone, tool, caller hoặc Reviewer.

[10 kiểm thử](../tests/test_tau2_jev_litemas.py) đều đạt, bao gồm kiểm tra nội dung prompt, giới hạn sửa sau khi quay lại, khác vai, khác lịch sử, STOP và cách ly ghi chú. Bản nguồn trước thay đổi được giữ trong `reference/tau2_jev_litemas.py` ở thư mục kết quả mới, khớp SHA-256 trong protocol Core cũ. Không ghi đè episode hay điểm Pilot54.

## 1. Đo trên cùng tình huống

Từ 13 task có review, 10 task nhận REVISE, 7 task có lượt quay lại sau hủy. Trong 60 lần hủy của Core cũ, một lần hết lịch sử. [Phép thử](../scripts/probe_tau2_feedback.py) dùng đủ 59 lượt còn lại, giữ nguyên quyết định router, đề xuất và phản hồi đã ghi. Khôi phục lịch sử nhìn thấy bởi expert, đối chiếu sự kiện với trạng thái JEV, khớp cấu hình vai và kiểm tra số token prompt đối chứng với trace cũ. Cả hai phía đều dùng suy luận Qwen mới, nhiệt độ 0, đảo thứ tự gọi giữa các cặp.

| Task | Lượt quay lại | Lặp khi thiếu feedback | Lặp khi nhận feedback | Hành động thay thế |
|---|---:|---:|---:|---|
| Airline 012 | 10 | 10 | 8 | 2 lần hỏi xác nhận |
| Airline 021 | 1 | 1 | 1 | — |
| Airline 040 | 4 | 4 | 4 | — |
| Retail 038 | 15 | 15 | 15 | — |
| Telecom 021 | 17 | 17 | 17 | — |
| Telecom 035 | 6 | 6 | 3 | 2 lần đọc và 1 lần hỏi |
| Telecom 037 | 6 | 6 | 4 | 2 lần hỏi |
| **Tổng** | **59** | **59** | **52** | **5 lần hỏi, 2 lần đọc** |

- Tỷ lệ nhận feedback trong đầu vào sau hủy tăng từ 0/59 lên 59/59. Tỷ lệ lặp giảm từ 100% xuống 88,14%. Có 3/7 task thay đổi ít nhất một hành động.
- Khi chỉ tính lượt đầu của mỗi nhóm task × vị trí lịch sử × lệnh và đối số, tỷ lệ lặp giảm từ 10/10 xuống 8/10. Trên cả 59 lượt, thay đổi tập trung ở 4/10 nhóm. Không xem 59 lượt là 59 quan sát độc lập.
- Token Qwen của các lượt đối chứng và có phản hồi là 654.884 và 677.116, tăng 3,39%. Không gọi lại JEV, Reviewer, caller hay evaluator trong phần này. Không thực thi thao tác ghi. 118 lần sinh hành động này không tạo thêm trial native.

## 2. Đọc cả bảy lượt đổi hành động

Các số dưới đây là số thứ tự route nguồn tính từ 1. Phân tích dựa trên feedback gốc, dữ liệu công khai và output mới. Hỏi thêm chỉ tạo cơ hội lấy bằng chứng. Phát lại một bước không cho biết khách sẽ trả lời thế nào.

| Task và lượt hủy | Đối chiếu hành động của expert với yêu cầu của Reviewer |
|---|---|
| Airline 012, lượt 32 | Khách từ chối hoàn vào thẻ quà tặng nhưng muốn dùng phương thức thanh toán gốc. Expert nêu rõ thẻ đó chính là phương thức duy nhất được ghi nhận và xin xác nhận lại trước khi đổi hạng. Đây là phản ứng phù hợp với mâu thuẫn. |
| Airline 012, lượt 38 | Expert nêu thẻ trong hồ sơ và hỏi lại về đổi hạng. Câu hỏi chưa tách riêng việc khách có chấp nhận nơi nhận hoàn tiền hay không. |
| Telecom 035, lượt 20 và 42 | Tạm hoãn bật roaming. Đọc dung lượng rồi, ở một trạng thái khác, kiểm tra lại đường dây. Các lệnh này không xác minh trực tiếp người dùng đang đi xa. |
| Telecom 035, lượt 45 | Hỏi khách có đang đi xa hay ở địa điểm khác. Câu hỏi nhắm đúng điều kiện còn thiếu trong policy. |
| Telecom 037, lượt 16 và 19 | Reviewer nêu thiếu quyền SMS. Expert lại yêu cầu kiểm tra mạng hoặc dung lượng. Lượt 19 còn yêu cầu khách dùng `get_data_usage`, vốn là tool phía dịch vụ. Cả hai đều chưa xử lý quyền bị thiếu. |

Hai trường hợp lặp nhiều nhất cũng là nơi có bằng chứng cụ thể. **Retail 038** vẫn đề xuất biến thể ô đã ghi `available=false` ở sự kiện e23. **Telecom 021** tiếp tục đề xuất khôi phục đường dây khi lịch sử phía dịch vụ chưa có trạng thái thanh toán mới. Cả 32 lượt thuộc hai task này đều lặp. Không suy ra rằng mọi phản đối của Reviewer đều đúng hoặc rằng mọi lệnh lặp đều sai.

## 3. Hội thoại native trên mẫu đã chọn

[Runner](../scripts/run_tau2_feedback.py) chỉ chạy ba ID đã chọn trước theo chi phí cũ thấp nhất từng miền trong nhóm bị ảnh hưởng. Đây là một lần chạy mới mỗi ID. Không chạy lại Single hoặc các phiên bản MAS khác.

| ID | Điểm cũ → mới | Review cũ → mới | Nhận lại sau hủy cũ → mới | Kết thúc mới |
|---|---:|---:|---:|---|
| Airline 021 | 1 → 1 | 7 → 0 | 0/1 → không phát sinh | Khách kết thúc |
| Telecom 035 | 1 → 0 | 23 → 42 | 0/6 → 13/13 | Hết 150 bước |
| Retail 038 | 0 → 0 | 46 → 3 | 0/15 → không phát sinh | JEV chọn STOP |
| Tổng | 2/3 → 1/3 | 76 → 45 | 0/22 → 13/13 | |

**Telecom 035** là ca duy nhất thực sự đi qua nhánh vừa sửa. Ở lượt sửa trực tiếp đầu tiên, expert yêu cầu khách dùng công cụ bật roaming của nhân viên. Khách nói họ chỉ có công cụ trên điện thoại. Từ vị trí lịch sử 36, expert vẫn đề xuất bật roaming dù Reviewer yêu cầu xác minh khách có đang đi xa. Cả 13 lượt quay lại sau hủy đều nhận đúng phản hồi và lặp lệnh. Cả 27 lượt sửa trực tiếp ở vị trí này cũng lặp. Yêu cầu sửa cuối không còn bước để xử lý. Các nháp bị phản đối chưa được thực thi.

**Retail 038** nhận lỗi từ tool vì đưa cả mặt hàng có mã cũ và mới trùng nhau vào lệnh sửa. Reviewer nêu chính xác hai mục cần loại. Trong ba lượt sửa trực tiếp, một lượt lặp lệnh, hai lượt chuyển sang văn bản nhưng vẫn liệt kê lại các mã trùng nhau và dừng ở giới hạn 512 token. Sau khi khách yêu cầu hủy, agent hủy đơn và trượt kiểm tra trạng thái cơ sở dữ liệu. **Airline 021** đặt vé thành công mà không có lượt review nào. Cả hai hội thoại đều không đi qua nhánh thay đổi.

Toàn bộ 31 lượt sửa trực tiếp mới nhận đúng feedback, trong đó 28 lượt lặp. Gộp cả hai đường truyền thì 41/44 lượt lặp. Không cộng vào mẫu 59 cặp ở mục 1. Việc số task đạt giảm từ 2 xuống 1 không ước lượng được tác động nhân quả vì đầu vào đã thay đổi theo hội thoại, chỉ có một task gặp lại điều kiện và chỉ chạy một trial.

## 4. Chi phí và quyết định

Ba trace native mới dùng 2.013.749 token phía dịch vụ và 0,06066 USD API, so với 3.314.911 token và 0,09009 USD trước đây. Mức giảm số dư OpenRouter quan sát trong runner là 0,05698 USD. Hai cách đo không cộng lại. Tổng credit Modal đã dùng tăng khoảng 0,44 USD giữa hai lần đo cho cả phép thử ghép cặp và hội thoại mới. Chi phí tính ngoài credit tại lần kiểm tra là 0 USD. Số liệu Modal có thể cập nhật trễ và chưa nhất thiết bao gồm hết thời gian chờ tắt GPU.

**Giữ bản sửa đường truyền. Chưa mở rộng tập đánh giá và chưa đổi expert.** Kết quả đủ để xác nhận feedback đến đúng nơi và đôi lúc khiến agent dừng ghi để hỏi thêm. Chưa có chứng cứ về khả năng tự sửa đối số ghi ngay sau hủy. Nếu tiếp tục, ưu tiên kiểm tra cách trình bày phản hồi cụ thể tại điểm quyết định trên các trạng thái đã lưu. Đo việc loại được mã hàng sai, kiểm tra được thanh toán hoặc xác minh được điều kiện roaming. Tránh coi mọi lần đổi hành động là sửa đúng hoặc tự động buộc agent làm theo Reviewer.

## 5. Kiểm tra lại kết quả

Từ thư mục gốc, chạy `python -B routerlab/scripts/audit_tau2_feedback.py` để kiểm tra hash nguồn lưu trữ, đối chiếu 118 output, ghép từng phản hồi với route nguồn và tính lại kết quả từ trace. [Script kiểm tra](../scripts/audit_tau2_feedback.py) ghi audit.json (audit cục bộ) trong thư mục đánh giá mới. Không cần API. Các file thô để trong kho chạy cục bộ.
