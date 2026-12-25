# Kiểm thử offline SR ToolSandbox v2.1

> Đã hoàn tất [test 657 episode](test_review1/README.md). Xem [khóa mã nguồn](../../docs/TOOLSANDBOX_REVIEW1_FREEZE_VI.md) và [dự toán các dòng còn thiếu](../thesis_current/README.md). Phần dưới ghi lại giai đoạn phát triển.

Đợt tiếp theo đã hoàn tất. Xem [pilot validation 52 episode và phân tích tuân thủ](pilot/README.md).

[Định nghĩa và thiết kế](../../docs/LITEMAS_V2_1_SR_VI.md) · [Adapter](../../src/routerlab/ts_sr_adapter.py) · [Đối chiếu trace cũ](../toolsandbox_sr_audit/README.md)

Phiên bản `ts-sr-v2.1`, SHA-256 của adapter tại lần kiểm thử là `d0b88e5e1631ceabf0ed667e70cd76bf4bf0c437d38e8f826f66966af431e868`. Trạng thái là đã kiểm thử cục bộ. Chưa dùng làm kết quả chính thức.

## Phát lại đầu ra đã lưu

Kiểm tra hash của 292 trace M4 theo [bảng từng episode](../../runs/litemas_v2/ts_option2_s42/reports/episodes.csv). Đối chiếu từng bản sửa với REVISE ngay trước đó. Chỉ giải mã bản sửa, không chạy lại policy, mô phỏng người dùng hoặc tính lại ETP.

| Loại đầu ra | Số lượt | v2 đọc được | v2.1 đọc được |
|---|---:|---:|---:|
| Batch công cụ | 10 | 9 | 9 |
| Câu hỏi làm rõ | 30 | 30 | 30 |
| Báo cáo native trực tiếp | 25 | 0 | 25 |
| Câu trả lời thiếu metadata | 113 | 0 | 0 |
| Trộn trường, thiếu thông tin | 6 | 0 | 0 |
| Tổng | 184 | 39 (21,2%) | 64 (34,8%) |

Cả 39 đầu ra hợp lệ trước đây được bảo toàn. 25 báo cáo đọc thêm có cùng nội dung JSON với đầu ra gốc, gồm 19 báo cáo tại điểm dừng InvalidRepair. Không suy ra số episode sẽ được cứu. Với 10 batch, môi trường dựng lại danh sách công cụ theo vai trò và scenario. Do trace không lưu trực tiếp giới hạn còn lại ở từng bước, replay dùng trần 7, đối chiếu trạng thái giải mã cũ, thứ tự và đối số từng lệnh đã đọc. Kiểm thử riêng xác nhận từ chối cả batch khi vượt mức còn lại.

## Kiểm thử ghép cặp

- 52 cặp chạy cục bộ, mỗi cặp dùng cùng ID validation và cùng router. Mỗi router Jev, Nemotron, Gemini và DeepSeek có 13 cặp. Mỗi lần dùng phản hồi giả lập, chủ động kích hoạt REVISE một lần cho outcome_verifier. v2 nhận báo cáo lồng và v2.1 nhận báo cáo trực tiếp tương đương. Tất cả cặp chỉ khác trường response_format của đúng một request SR. Số lượt gọi, dispatch, số lệnh công cụ và lý do dừng khớp nhau. Đây là kiểm tra đường truyền và logic, không đánh giá hành vi model.
- 84 kiểm thử đạt, bao gồm kiểm thử giao thức v2 và SR API-Bank. Xác nhận từ chối suy diễn thông tin thiếu, giữ bộ kiểm tra bằng chứng và vai trò của ToolSandbox, từ chối batch sai, khôi phục decoder cũ sau lỗi và bảo vệ hạn mức pilot.
- Khóa v1 khớp 59 tệp. Cả 82 tệp được liệt kê trong khóa offline v2 khớp hash. Lệnh kiểm tra toàn thư mục v2 vẫn báo thêm hai tệp chưa có trong khóa là finqa.py và wikisql.py. Giữ nguyên cả hai tệp và khóa.

## Kiểm chứng tiếp theo

Chỉ pilot mới kiểm tra được nhà cung cấp có chấp nhận JSON Schema, tuân thủ các nhánh lựa chọn và sinh đủ metadata hay không. Trong trace mới, so sánh sr_requests, sr_schema_match, sr_error, đề xuất ngay trước và sau REVISE và kết quả native. Tách trường hợp model dùng định dạng tương thích cũ khỏi trường hợp tuân thủ schema mới. Đọc riêng lỗi reviewer, không tự diễn giải thành verdict. Không suy ra tác động SR từ chênh lệch giữa M2 và M4.

Pilot dự kiến 13 × 4 = 52 episode. Chi phí OpenRouter ghi nhận của M4 cũ trên 292 episode là 0,5680 USD, còn bốn mục chưa xác nhận theo bảng tổng hợp. Ngoại suy đơn giản là 0,1012 USD. Dự trù 0,10–0,20 USD vì các episode có thể chạy lâu hơn sau khi sửa. Đây là ước tính, chưa tính phí dịch vụ bên ngoài nếu có. Dữ liệu pilot nằm riêng tại `runs/litemas_v2_1/ts_m4_validation_s42`. Không ghi vào ma trận test.

## Tái kiểm tra

Từ routerlab, dùng môi trường ToolSandbox native có các phụ thuộc API-Bank, thêm src và scripts vào PYTHONPATH. Ba lệnh sau không yêu cầu khóa thật. Lệnh cuối chỉ kiểm tra danh sách pilot.

```text
python -B -m pytest -q -p no:cacheprovider tests/test_ts_sr_pilot.py tests/test_ts_sr_adapter.py tests/test_v2_protocol.py tests/test_apibank_structured_regeneration.py
python -B scripts/check_ts_sr_adapter.py
python -B scripts/pilot_ts_sr_adapter.py
```
