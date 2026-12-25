# SkillOrchestra-DM trên API-Bank Train-100 sau khi bổ sung kiểm tra và chuyển giao

## Kết quả

Mỗi cấu hình chạy một lần trên 100 task replay. Dùng Qwen3.5-9B và cùng các quan sát công khai. Đợt này gồm 400 lượt mới. Tái sử dụng nguyên vẹn 200 lượt SkillOrchestra-DM trước đây. Tổng phí OpenRouter của đợt mới là 0,154971 USD, gồm cả hai bản Single và hai router cải tiến. Phí tính trên toàn bộ task, kể cả các lượt không hoàn thành.

Coverage yêu cầu tất cả thao tác trong fixture đã thực hiện thành công. Finish ghi nhận câu trả lời cuối. Cột Cả hai yêu cầu đồng thời đạt hai điều kiện trên cùng task. Không chỉ số nào kiểm chứng câu trả lời cuối đúng và đầy đủ theo ETP. Dừng lặp ghi nhận điều kiện dừng vì cùng một hành động ba lần liên tiếp.

| Cấu hình | Coverage | Finish | Cả hai | Dừng lặp | USD |
|---|---:|---:|---:|---:|---:|
| Single-30 theo prompt cũ | 8 | 22 | 8 | 78 | 0,036023 |
| Single-30 cùng cách biểu diễn schema | 79 | 21 | 17 | 79 | 0,031772 |
| SkillOrchestra-DM Jev 1.14 cũ | 51 | 74 | 51 | 25 | 0,072819 |
| SkillOrchestra-DM Nemotron cũ | 53 | 75 | 53 | 25 | 0,067472 |
| SkillOrchestra-DM cải tiến Jev 1.14 | 84 | 99 | 84 | 0 | 0,045242 |
| SkillOrchestra-DM cải tiến Nemotron | 80 | 100 | 80 | 0 | 0,041934 |

Trước khi chạy phiên bản cải tiến, mục tiêu trên tập phát triển là vượt 79/100 coverage của Single đối chứng và 53/100 ở cột Cả hai của bản DM cũ tốt nhất. Cả hai router đạt hai mục tiêu. Jev tốn thêm 0,01347 USD so với Single đối chứng. Nemotron tốn thêm 0,01016 USD.

## Điều gì thay đổi

- Single-30 dùng prompt và dạng yêu cầu của Single-30 API-Bank trước đây, cùng replay Train-100. 63 hành động đầu sai tên hoặc định dạng, gồm 45 lần chọn ToolSearcher khi không có, 10 lần dùng tên mẫu ToolName và 8 lần không parse được. Vì vậy có thêm Single-30 đối chứng để kiểm tra ảnh hưởng của cách trình bày API.
- [Biểu diễn dùng chung](../../../src/routerlab/apibank/skill_grounding.py) đưa chữ ký hàm, tên và kiểu tham số, mô tả, lịch sử và hướng dẫn tìm công cụ khi có vào worker. Single đối chứng dùng cùng biểu diễn này. Mỗi bước tự sinh một hành động hoặc Finish. Cả hai bản Single có tối đa 30 hành động.
- [SkillOrchestra cải tiến](../../../src/routerlab/apibank/skill_recovery.py) giữ handbook cũ, 10 hành động môi trường, 6 lượt sinh mỗi hành động và 30 lượt sinh worker. Danh sách mode và worker được thu hẹp theo công cụ đang thấy, lịch sử thành công, lỗi và ngân sách. Trước khi thực thi, mã kiểm tra cú pháp, tên hàm, trường bắt buộc, trường thừa và hành động đã thử có cùng tên và tham số. Nếu bị chặn, nháp cùng lý do quay lại router. Binder sửa tham số, Verifier rà yêu cầu còn thiếu hoặc tổng hợp câu trả lời. Những lượt sửa vẫn tiêu tốn ngân sách. Khi chỉ còn một lựa chọn thì không gọi DM. Bộ kiểm tra không đọc fixture, nhãn hay dữ liệu tương lai.
- Tổng số lần sinh của Proposer/Binder/Verifier là 178/49/116 với Jev và 190/48/107 với Nemotron. Mỗi router thực hiện 338 quyết định. Hệ thống chặn 46 nháp của Jev và 58 nháp của Nemotron. Có 5 và 7 lần điều phối theo lựa chọn duy nhất. Một task Jev không phát hành được hành động. Việc chặn lặp giống hệt có thể bất lợi nếu tác vụ thực tế yêu cầu gọi lại cùng tham số, chẳng hạn kiểm tra trạng thái sau khi thay đổi.
- Ví dụ T1-4722 có hai yêu cầu. Single đối chứng ghép hai API vào một lượt nên parser từ chối. Cả hai hệ cải tiến gọi từng API ở hai bước riêng rồi gửi Finish. Ở T3-1082, người dùng chỉ hỏi nhà cung cấp. Cả hai hệ đã trả đúng tên. Truy vấn giá là yêu cầu bổ sung của fixture, nên thiếu coverage ở đây không chứng minh dừng sớm.

## Đọc kết quả cho khóa luận

| Coverage | L1 (66) | L2 (17) | L3 (17) | Fit (80) | Ngoài fit (20) |
|---|---:|---:|---:|---:|---:|
| Single đối chứng | 57 | 11 | 11 | 63 | 16 |
| Jev cải tiến | 60 | 14 | 10 | 68 | 16 |
| Nemotron cải tiến | 60 | 13 | 7 | 66 | 14 |

Trên 100 task, Jev thắng 6 và thua 1 về coverage so với Single đối chứng, McNemar chính xác hai phía p = 0,125. Nemotron thắng 6 và thua 5, p = 1. Đây là kiểm tra thăm dò, chưa hiệu chỉnh đa so sánh hay cụm task. Chưa đủ bằng chứng ở mức 5% để kết luận coverage vượt Single đối chứng. Mức tăng mạnh nhất quan sát được là khả năng kết thúc sau khi thực hiện đủ công cụ. Kiểm tra định dạng, cơ chế chuyển vai, hướng dẫn và bước tổng hợp đều thay đổi nên không thể quy toàn bộ mức tăng cho riêng DM.

80 task đã đóng góp vào handbook. 20 task còn lại cũng từng được dùng trong phát triển. Trên 20 task, Single đối chứng, Jev và Nemotron lần lượt đạt 3, 16 và 14 ở cột Cả hai. Tập ETP-242 chưa chạy. Cần đánh giá ETP riêng trước khi kết luận về chất lượng thực tế.

## Đối soát và tái kiểm

- Single gốc dừng một lượt do đầu ra chạm 512 token. Đã đưa chính phản hồi lưu sẵn vào parser theo Backend.generate, giữ bản protocol ban đầu và bản sau khi sửa xử lý length. Đối chứng bị gián đoạn đường truyền sau 67 task. Đã khớp 325 phản hồi với số dư và tiếp tục từ journal. Không loại task nào. Không dùng thời gian của các lượt khôi phục để so sánh latency.
- [Runner](../../../scripts/apibank_skill_compare.py) dùng các tên single30, matched và recovery. [Script kiểm tra](../../../scripts/report_apibank_skill_compare.py) dựng lại payload và thực thi lại trên replay ngoại tuyến, đối chiếu kết quả, giới hạn lượt, request ID, chi phí và hash. 3.748 phản hồi riêng biệt trên 600 trace.
- Từ thư mục routerlab, thiết lập môi trường như [tài liệu chung](../README.md), chạy `& $py -B scripts/report_apibank_skill_compare.py` để kiểm tra mà không gọi API. Cần các thư mục run cục bộ.
- [Tổng hợp](summary.csv) · [Từng task](episodes.csv) · [So sánh ghép cặp](paired.csv) · [SHA-256](locked.json)
