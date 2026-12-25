# SkillOrchestra-DM trên API-Bank Train-100 sau khi điều chỉnh tìm kiếm và phục hồi

[Chi tiết từng task](paired.csv) · [Bảng tổng hợp](summary.csv) · [Hash 600 trace V2, V3 và V3.1](traces.json) · [Baseline Single đã khóa](../single_matched_v1.lock.json) · [Thẩm định ban đầu](../trace_audit/README.md)

## Kết quả thăm dò

Giữ nguyên Qwen3.5-9B, handbook, môi trường replay, scorer và Single matched v1. Mỗi cặp router và chính sách có đủ 100 task giống nhau. MAS có tối đa 10 hành động, 30 lượt sinh worker, 6 lượt sinh cho mỗi hành động. Tìm kiếm dự phòng nội bộ tiêu thụ một hành động và không gọi worker. Single tối đa 30 hành động. Coverage yêu cầu các tên API trong fixture đã được gọi thành công. Finish chỉ kiểm tra có trả lời cuối. Hai metric này chưa xác minh nội dung theo End Task Pass.

| Phiên bản | Coverage | Finish | Cùng đạt | L1 /66 | L2 /17 | L3 /17 | Ngoài fit /20 | Request | USD toàn trace |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Single đã khóa | 79 | 21 | 17 | 57 | 11 | 11 | 16 | 465 | 0,03177 |
| Jev V2 | 84 | 99 | 84 | 60 | 14 | 10 | 16 | 681 | 0,04524 |
| Jev V3 | 86 | 99 | 86 | 60 | 16 | 10 | 17 | 638 | 0,04201 |
| Jev V3.1 | 87 | 100 | 87 | 60 | 17 | 10 | 17 | 634 | 0,04188 |
| Jev rút gọn, replay | 87 | 100 | 87 | 60 | 17 | 10 | 17 | 635 | 0,04200 |
| Nemotron V2 | 80 | 100 | 80 | 60 | 13 | 7 | 14 | 683 | 0,04193 |
| Nemotron V3 | 85 | 99 | 85 | 60 | 17 | 8 | 17 | 655 | 0,03987 |
| Nemotron V3.1 | 85 | 100 | 85 | 60 | 17 | 8 | 17 | 657 | 0,04019 |
| Nemotron rút gọn, replay | 85 | 100 | 85 | 60 | 17 | 8 | 17 | 648 | 0,03954 |

Cột ngoài fit là coverage. 80 task đóng góp vào handbook và 20 task còn lại đã được xem trong phát triển. Các phiên bản điều chỉnh dựa trên lỗi ở cả hai nhóm. Không dùng các số này để tuyên bố hiệu quả trên dữ liệu chưa quan sát. Không chạy ETP-242 trong đợt này.

## Thiết kế và đối soát

- [V3](../../../src/routerlab/apibank/skill_recovery_v3.py) sử dụng câu người dùng gần nhất chưa tìm khi có lỗi, kết quả tìm rỗng hoặc router chọn Search Binder. Nếu cần sinh truy vấn mới, Binder trả từ khóa dưới dạng JSON hoặc trả quyền điều phối. Tạm loại vai trò có nháp bị chặn trong cùng bước, ngoại trừ trường hợp chỉ còn Answer. Binder có một lượt xem xét lại sau lỗi và Answer nhận hướng dẫn phân biệt thiếu bằng chứng với kết quả âm. Chỉ thử với công cụ tìm kiếm cục bộ và dữ liệu mô phỏng.
- [V3.1](../../../src/routerlab/apibank/skill_refinement.py) bổ sung truy vấn cho yêu cầu trước khi truy vấn đầu rỗng và chỉ mới tìm câu cuối. Adapter đóng gói lại chuỗi Finish nếu lỗi dấu nháy. Thử thêm hai kiểm tra Binder, gồm đối chiếu chuỗi trước thực thi và xem lại một tìm kiếm thất bại sau khi thu được giá trị đầu vào khớp. Phân loại lookup dựa vào tên hàm trong replay, chưa đủ bảo đảm thao tác chỉ đọc khi chuyển sang môi trường thật.
- [Bản rút gọn](../../../scripts/report_apibank_skill_trial.py) tắt hai lượt kiểm tra Binder bổ sung của V3.1 khi chạy đơn luồng ngoại tuyến. Mỗi task phải có một chuỗi phản hồi đã lưu khớp liên tục từ đầu. Tại mỗi bước, mã loại mọi nguồn khác payload hoặc khác phản hồi đã dùng, không chọn theo điểm. 198 lượt dùng tiền tố V3 và 2 lượt dùng V3.1. Đây là kiểm tra loại bỏ thành phần sau khi xem kết quả. Kết quả không bảo đảm model sẽ sinh giống hệt nếu chạy mới.
- [Runner](../../../scripts/apibank_skill_trial.py) xác minh khóa Single và hash trace cũ, chỉ dùng lại phần đầu có cùng vai trò, endpoint và payload. Sau lần khác đầu tiên gọi mới đến hết lượt. V3 cần 225 request mới trên 47 lượt, phí 0,016190771 USD. V3.1 cần 64 request mới trên 12 lượt, phí 0,004629041 USD. Tổng phí mới 0,020819812 USD. Cột USD toàn trace cộng phí lịch sử và phí mới cho từng chính sách. Không cộng các hàng để suy ra số tiền đã trừ. Không dùng thời gian có cache để đánh giá latency.
- Một lần kết nối Jev ở T3-1138 bị timeout. Đã kiểm tra 59 request mới lưu trong journal V3.1, số dư khớp ledger tại thời điểm gián đoạn. Đã lưu biên bản cục bộ rồi hoàn tất đúng lượt còn thiếu. Không loại mẫu. Phát lại kiểm tra được 1.293 request V3 và 1.291 request V3.1, gồm tiền tố cũ. Single đã phát lại 465 phản hồi.

## Bằng chứng từ hành vi

- So V2, Jev V3.1 phục hồi T2-6434, T2-7085, T2-8119. Nemotron phục hồi T2-6434, T2-8119, T2-8377, T2-8737 và T3-1006. Cả hai không mất task đạt coverage trước đó. 7/8 lượt tăng thuộc L2. Không tăng L1. L3 chỉ tăng một lượt ở Nemotron.
- T2-6434 mở được schema bảo quản, tách được tình trạng thu hồi Panadol và cách bảo quản Aspirin. T2-7085 Jev tìm danh sách bác sĩ sau khi lấy thông tin bệnh nhân. T2-8119 cả hai dùng đúng get_supplement_info. T2-8377 Nemotron lấy lịch sử thanh toán và quyền lợi hỗ trợ.
- T2-8737 Jev V3 chỉ tìm tác dụng phụ sau khi truy vấn đầu rỗng. V3.1 tìm cả câu hỏi đầu, rồi gọi được cả hai API. Đây là task duy nhất Jev tăng coverage từ V3 sang V3.1.
- T3-1006 Nemotron sửa được đối số thành bread. Kết quả chỉ có carbohydrate_content bằng 15.0. Câu trả lời tự thêm đơn vị gram. Ở T1-5727, dù đã sửa được dấu nháy để gửi Finish, Nemotron diễn giải thiếu quan sát thành không có mẫu máy. Hai ví dụ cho thấy giới hạn khi chỉ nhìn coverage và Finish.
- 8/8 lượt kiểm tra chuỗi bổ sung trả lại nguyên văn nháp ban đầu, kể cả ngày tự thêm năm và cụm tên giường bị rút gọn. T3-1210 cả hai Binder lại đề xuất API rating đã thành công thay vì dùng rating để tra phòng khám. Luật V2 cấm lặp có thể chặn tra lại cùng giá trị. Trace không cho thấy Binder đã thử đúng lời gọi đó sau khi có rating. Tắt cả hai kiểm tra giữ nguyên coverage và Finish, giảm tổng 1.291 còn 1.283 request. Jev tăng một request, Nemotron giảm chín.
- Trên 80 task fit V3.1, bỏ các bước ép chọn và bước adapter, số lựa chọn Search Binder do DM chỉ định và worker trực tiếp thực hiện bằng 0 ở cả hai router. Act Binder có 16/11, Verify Verifier có 7/22 theo thứ tự Jev/Nemotron. Học lại điểm kỹ năng theo trạng thái từ các quan sát này thiếu đối chứng cùng trạng thái và thiếu dữ liệu cho Search Binder. Giữ nguyên handbook. Nếu cần đánh giá riêng, lấy thêm lựa chọn đối chứng trên cùng trạng thái của 80 task fit.

## Diễn giải cho khóa luận

So với Single, Jev V3.1 thắng 9 thua 1 trên coverage, McNemar chính xác hai phía p = 0,0215. Nemotron thắng 9 thua 3, p = 0,1460. So với V2 tương ứng, Jev thắng 3 thua 0, p = 0,25 và Nemotron thắng 5 thua 0, p = 0,0625. Các kiểm tra chỉ mang tính mô tả, chưa hiệu chỉnh cho nhiều thử nghiệm, phụ thuộc theo cụm hoặc chọn cấu hình trên cùng dữ liệu. Không quy toàn bộ thay đổi cho riêng router hay một cải tiến. Cân nhắc bản rút gọn cho lần xác nhận độc lập. Trước khi chuyển benchmark cần phân loại thao tác theo metadata, xác minh an toàn thử lại và xử lý dữ liệu người dùng trong truy vấn dự phòng.

## Tái kiểm ngoại tuyến

Từ routerlab với môi trường như [hướng dẫn chung](../README.md) và thư mục runs đã lưu. Các lệnh sau không gọi OpenRouter.

```powershell
& $py -B scripts/report_apibank_skill_trial.py
& $py -B -m pytest -q -p no:cacheprovider tests/test_apibank_skill_refinement.py tests/test_apibank_skill_v3.py tests/test_apibank_matched_freeze.py tests/test_apibank_skill_recovery.py tests/test_apibank_skill.py
```
