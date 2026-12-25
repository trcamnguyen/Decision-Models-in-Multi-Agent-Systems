# Cơ hội cải tiến SkillOrchestra-DM trên API-Bank

Đã kiểm tra đủ 200 trace của phiên bản recovery, mỗi router chạy 100 task. Mốc đối chiếu chính là [Single matched v1 đã khóa](../single_matched_v1.lock.json). Bảng so sánh 600 lượt đã phát lại thành công. Không chạy inference mới, không sửa luật chấm, môi trường hoặc chính sách của các agent. Đây là nghiên cứu thăm dò trên tập phát triển đã xem. Không suy ra ETP hoặc tác động nhân quả từ chênh lệch coverage.

## Đường cơ sở

| Trên 100 task | Single đối chứng | Jev | Nemotron |
|---|---:|---:|---:|
| Đủ API theo fixture | 79 | 84 | 80 |
| Có trả lời cuối | 21 | 99 | 100 |
| Cả hai | 17 | 84 | 80 |
| Chi phí USD của lượt đã lưu | 0,03177 | 0,04524 | 0,04193 |

Hai router cùng đạt 79, cùng thiếu 15, chỉ Jev đạt 5, chỉ Nemotron đạt 1. Có 36 lượt thiếu coverage trên 21 task khác nhau. [Danh sách từng lượt](misses.csv) phân biệt thiếu schema, API đã gọi với tham số khác fixture, thiếu bước phụ thuộc và ca cần xem lại độ phù hợp giữa fixture với yêu cầu. Các phân tích dùng fixture sau khi chạy. Không truyền danh sách API đích hoặc giá trị kỳ vọng vào controller.

## 1. Ưu tiên tìm lại công cụ cho phần yêu cầu còn thiếu

**Hành vi.** Ở T2-7085, sau khi đã lấy thông tin bệnh nhân, cả hai hệ tìm bằng cardiology và nhận danh sách rỗng. Ở cùng trạng thái, Jev gửi câu trả lời không tìm thấy bác sĩ. Nemotron thử lại với doctor, mở được get_doctor_list rồi tìm ra hai bác sĩ. Kết quả tìm schema rỗng chưa chứng minh dữ liệu nghiệp vụ rỗng. Ở T2-8119, hai bản cũ tìm Omega-3 nutritional supplement thành công. Hai bản mới tìm Omega-3 rồi nutrition và gọi nhầm nutrition_info.

**Kiểm tra bằng replay cục bộ.** Dùng bộ tìm kiếm có sẵn trả tối đa 5 schema mỗi truy vấn. Đưa từng câu người dùng gốc vào tìm kiếm, giữ nguyên danh sách công cụ quan sát được từ các lượt đã chạy. Kiểm tra bao nhiêu task có đủ tên API yêu cầu trong tập kết quả. Không dùng từ khóa fixture để truy vấn. Thử quy tắc kích hoạt một lần cho mỗi task có ToolSearcher khi đã chọn search với Binder hoặc khi có API báo lỗi. Chỉ dùng sự kiện công khai. Đây là phép hợp hai tập kết quả ngoại tuyến, không thay đổi đường đi đã lưu.

| L2 và L3, 34 task/router | Đã thấy đủ schema | Chỉ dùng câu người dùng | Hợp thêm khi kích hoạt | Task kích hoạt | Lượt tìm bổ sung |
|---|---:|---:|---:|---:|---:|
| Jev | 30 | 33 | 34 | 11 | 14 |
| Nemotron | 29 | 33 | 34 | 12 | 16 |

- Riêng tìm bằng câu gốc bỏ sót T3-1006. Vì vậy giữ tìm kiếm hiện tại. Nếu thử nhánh dự phòng, mỗi lần tìm vẫn tiêu hao ngân sách và phải ghi log như bình thường. Tránh đưa nguyên văn thông tin cá nhân vào dịch vụ ngoài. Phép thử chỉ dùng tìm kiếm nội bộ.
- Ở T3-1210 cả hai hệ lấy ngưỡng 4,5 để gọi ClinicSearchAPI mà chưa gọi API đo rating. Fixture yêu cầu kết quả rating trước. Phép hợp giúp nhìn thấy schema còn thiếu, chưa bảo đảm gọi theo thứ tự đúng.
- 34/34 là độ phủ **tên công cụ**, không phải số task hoàn thành. Chưa đo khả năng router chọn đúng khi có thêm công cụ, chi phí hay mức tăng điểm đầu cuối. [Kết quả chi tiết](retrieval.csv).

## 2. Sửa chỗ chuyển giao giữa Search, Binder và Verifier

[Thống kê từng vai trò](roles.csv) cho thấy 39 lượt search__binder gồm 12 Jev và 27 Nemotron. Chỉ 10 bản nháp gọi ToolSearcher, 8 lần mở thêm schema. Trong 29 lượt còn lại, 22 bản nháp bị chặn, 6 gọi API nghiệp vụ và 1 gửi Finish. Hai lần gọi API nghiệp vụ đã thành công. Ép mọi đầu ra không đúng mode thành lỗi có thể loại mất các bước hợp lệ.

Ở T2-6434, người dùng hỏi thông tin thu hồi của Panadol và cách bảo quản Aspirin. Cả hai hệ dùng API thu hồi cho Aspirin. Mỗi hệ lại sinh đúng thao tác bị chặn 5 lần trong cùng một bước. Jev còn bị loại câu cuối do định dạng. Trên toàn tập, Jev có 13 và Nemotron có 11 lần bản nháp vừa bị chặn lại xuất hiện nguyên văn và bị chặn tiếp. Vì vậy chỉ số dừng do lặp bằng 0 không phản ánh vòng lặp nội bộ.

**Đề xuất.** Dùng đầu ra có kiểu cho search, chỉ sinh từ khóa và đóng gói lời gọi bằng adapter. Cho phép trả lại quyền điều phối nếu đã có công cụ phù hợp. Khi trùng đúng bản nháp bị chặn, tạm loại cặp mode–worker vừa sinh nháp đó trong lần quyết định kế tiếp. Đo số nháp trùng, số lần thực sự mở thêm schema và số yêu cầu đã trả lời, không chỉ tỷ lệ tuân thủ mode.

## 3. Kiểm tra bằng chứng trước khi kết thúc và sửa tham số một lần

- T3-1006 có cùng trạng thái sau khi FoodNutritionAPI từ chối slice of bread. Jev chuyển sang Binder, đổi thành bread và nhận 15. Nemotron trả lời không xác định được. Không suy ra đơn vị từ một số trần.
- T1-3635 có hai yêu cầu riêng. Nemotron chỉ tra thông tin khẩn cấp nhưng câu cuối nói không có yêu cầu về động đất. Jev gọi sai giá trị vị trí rồi trình bày là không có thông tin. Với T2-7085, việc không tìm ra công cụ cũng bị mô tả thành không có bác sĩ. Đây là lỗi về bằng chứng cho câu trả lời.
- Mỗi router có 8 lượt thiếu coverage trong đó API đích không có điều kiện tiên quyết đã được gọi nhưng Replay từ chối tham số khác fixture. Ví dụ T1-4181 rút gọn king-size bed và city view. Ở T3-1054 và T3-1138, New York City khác New York và 08:00 khác 8:00 AM theo replay. T1-4481 dùng food đúng ví dụ schema nhưng fixture đòi food allergy. Không quy cả 8 lượt cho lỗi định tuyến.

**Đề xuất.** Trước Finish, kiểm tra từng yêu cầu có kết quả nghiệp vụ hoặc lời giải thích đúng giới hạn chưa. Khi phù hợp cho phép Binder thử một biến thể có căn cứ trong câu người dùng hoặc schema. Với thao tác ghi, không thử lại khi trạng thái thực thi chưa rõ. Không ánh xạ cứng giá trị theo fixture. Với lỗi không có quan sát, câu trả lời phải nêu thiếu bằng chứng. Tách riêng đánh giá thao tác và chất lượng câu trả lời.

## 4. Có nên học lại handbook?

Handbook cũ tổng hợp nháp LiteMAS trước khi có worker mới. search__binder có 0/54, answer__verifier chỉ có 0/1 và verify__verifier có 1/9. Hai cặp verify__binder và answer__proposer hiện không nằm trong lựa chọn của controller. Trong log mới answer__verifier phát hành 172 Finish trên 183 dispatch, trong đó 142 lần đã có coverage. Đây là thống kê mô tả theo ngữ cảnh được chọn, không tương đương với chỉ số năng lực trước đó.

Trong [6 task có coverage khác nhau](differences.csv), T2-7085, T3-1006, T3-1133 có lựa chọn DM khác nhau trước khi quan sát khác đi. T2-8377, T2-8737, T3-1126 xuất hiện khác biệt đầu tiên ở đầu ra Qwen dù cùng payload và vai trò. Log ba ca sau ghi nhận provider khác nhau. Dữ liệu không chứng minh provider hay handbook là nguyên nhân.

**Đề xuất có điều kiện.** Sau khi chốt giao diện Search, dùng 80 task fit để xây hồ sơ mới cho đúng sáu cặp đang dùng. Chia theo trạng thái tìm lần đầu, tìm lại sau thất bại, sửa tham số và kết thúc. Tại các điểm có nhiều lựa chọn, thử hai worker trên cùng trạng thái công khai và cùng provider, cố định prefix. Đo khả năng mở schema, tiến triển thao tác, trả lời có bằng chứng và chi phí theo vai trò. Giữ chỉ số không rõ với mẫu quá ít. So sánh cùng policy với handbook cũ và mới, không đổi prompt worker ở phép so sánh này. 20 task ngoài fit đã được quan sát, chỉ dùng cho kiểm tra phát triển. Không có bằng chứng hiện tại để ước lượng mức tăng nhờ học lại.

## Những ca không nên dùng để ép gọi thêm API

Ở T3-1082 người dùng chỉ hỏi nhà cung cấp và cả hai hệ đã nêu Wheelchairs R Us. Ở T3-1115 cả hai đã trả giá MRI 1.500 USD. Hai fixture còn yêu cầu giá thuê và mô tả MRI tương ứng. T3-1133 cũng cần phân biệt việc liệt kê nhà trị liệu với tra chi tiết người đầu tiên. Ngược lại T3-1154 còn có chi phí bổ sung, T3-1165 chỉ trả con số khi được hỏi giải thích. Giữ nguyên điểm proxy và rà soát chất lượng độc lập trước khi rút kết luận.

## Tái kiểm ngoại tuyến

Từ thư mục routerlab, dùng môi trường trong [hướng dẫn chung](../README.md). Cần các log đã lưu. Script kiểm tra không chạy inference.

```powershell
& $py -B scripts/verify_apibank_single_matched.py
& $py -B scripts/audit_apibank_skill_recovery.py
& $py -B -m pytest -q -p no:cacheprovider tests/test_apibank_matched_freeze.py tests/test_apibank_skill_recovery.py tests/test_apibank_skill.py
```

[Khóa Single](../single_matched_v1.lock.json) lưu hash của prompt, mã liên quan, manifest, protocol và 100 trace. [Kiểm tra](../../../scripts/verify_apibank_single_matched.py) phát lại 465 phản hồi và kiểm tra payload, kết quả, phí. Việc xác minh không đọc handbook. [Script phân tích](../../../scripts/audit_apibank_skill_recovery.py) đối chiếu 200 hash recovery với kết quả đã khóa, kèm ghi chú đọc trace theo từng task.
