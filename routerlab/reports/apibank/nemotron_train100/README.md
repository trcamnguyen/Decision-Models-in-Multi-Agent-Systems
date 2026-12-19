# Nemotron Decision 8B trên API-Bank Train-100

**Progress Features là ứng viên nên ưu tiên thử tiếp.** Trên cùng 100 nhiệm vụ, số nhiệm vụ gọi đủ API tham chiếu tăng từ 46 lên 57. Thêm Dynamic Action Masking vẫn đạt 57. Mask giảm số lượt sinh nhưng kết quả giảm ở Level 3. Đây là thí nghiệm chọn phương pháp trên tập phát triển. Chưa có kết luận về độ chính xác cuối nhiệm vụ hoặc khả năng tổng quát hóa sang tập test 242.

## Thiết kế

Ba cấu hình dùng cùng bộ điều phối LiteMAS, với Nemotron 3.5 Decision 8B thay Jev cho cả sàng lọc và chọn hành động tiếp theo. Trong dữ liệu, `jev` chỉ logic LiteMAS gốc, `jev_progress` thêm đặc trưng tiến độ, `jev_progress_mask` thêm cả lọc hành động. Mỗi cấu hình chạy 1 lần trên mỗi nhiệm vụ trong [Train-100](../../../validation/apibank_train100/README.md). Thứ tự cấu hình xoay vòng theo mã nhiệm vụ. Expert dùng Qwen3.5-9B, reviewer dùng DeepSeek V4.1 Flash 1214. Giới hạn 10 hành động, 6 lượt sinh mỗi hành động, 30 lượt sinh toàn nhiệm vụ tính cả reviewer. Quyết định sàng lọc và định tuyến tính riêng.

Môi trường phát lại kiểm tra tên, tham số và điều kiện tiên quyết trước khi trả quan sát đã ghi. **Bao phủ** nghĩa là tập tên API nghiệp vụ có kết quả trùng tập tham chiếu. **Finish** nghĩa là gửi câu trả lời có nội dung. **Cả hai** đòi hỏi đồng thời hai điều kiện trên. Không chỉ số nào kiểm tra độc lập nội dung trả lời hay trạng thái cuối. Lời gọi khác bản ghi có thể hợp lý mà vẫn không nhận được quan sát. Chỉ dùng các kết quả này để phát triển chính sách, không báo cáo như End Task Pass.

## Kết quả trên cùng 100 nhiệm vụ

| Cấu hình | Bao phủ | Finish | Cả hai | Lượt sinh | Trong đó review | Quyết định | Phí thực tế (USD) | Ước tính nếu mọi quyết định đều trả phí (USD) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| LiteMAS gốc | 46 | 57 | 45 | 967 | 171 | 1.371 | 0,1284 | 0,1488 |
| Thêm Progress | 57 | 69 | 55 | 1.129 | 212 | 1.571 | 0,1609 | 0,1762 |
| Thêm Progress và Mask | 57 | 71 | 56 | 1.068 | 180 | 1.546 | 0,1488 | 0,1699 |

| Bao phủ | L1 (66) | L2 (17) | L3 (17) | Dừng do lặp | Không có bản nháp được duyệt | Hết lượt sinh |
|---|---:|---:|---:|---:|---:|---:|
| LiteMAS gốc | 27 | 12 | 7 | 14 | 28 | 0 |
| Thêm Progress | 36 | 13 | 8 | 5 | 24 | 2 |
| Thêm Progress và Mask | 40 | 12 | 5 | 5 | 22 | 1 |

So với Progress, Mask tăng 4 nhiệm vụ L1 nhưng mất 1 ở L2 và 3 ở L3. Số lượt sinh giảm 61 (5,4%) và số review giảm 32. Sau khi quy đổi các quyết định miễn phí về cùng đơn giá, mức tiết kiệm ước tính là 3,6%. Chỉ có 17 nhiệm vụ mỗi cấp L2 và L3 nên không suy rộng xu hướng này.

## So sánh ghép cặp về bao phủ

Thắng là cấu hình sau bao phủ được nhiệm vụ mà cấu hình trước bỏ lỡ. Kiểm định McNemar chính xác hai phía dùng số cặp bất đồng. Hiệu chỉnh Holm trên ba cặp của cùng chỉ số. Đây là phân tích khám phá trên tập phát triển, mỗi cặp chỉ có một lần chạy cho từng cấu hình.

| Cấu hình sau so với trước | Thắng | Thua | Hòa | Chênh lệch (điểm %) | p thô | p sau Holm |
|---|---:|---:|---:|---:|---:|---:|
| Progress so với gốc | 17 | 6 | 77 | +11 | 0,0347 | 0,1041 |
| Progress và Mask so với gốc | 18 | 7 | 75 | +11 | 0,0433 | 0,1041 |
| Progress và Mask so với Progress | 8 | 8 | 84 | 0 | 1,0000 | 1,0000 |

Sau hiệu chỉnh, chưa có cặp nào đạt ngưỡng 5%. Hai biến thể có cùng độ bao phủ tổng nhưng khác kết quả trên 16 nhiệm vụ. Trong 16 nhiệm vụ này, chỉ 8 nhiệm vụ thực sự kích hoạt mask, gồm 6 thắng và 2 thua. Các lượt chạy độc lập có thể khác nhau cả trước khi mask được áp dụng. Không thể quy toàn bộ thay đổi cho thao tác lọc lựa chọn.

## Kiểm tra hành vi

- Qwen có 434 bản nháp sử dụng nguyên tên minh họa `ToolName` và 1.295 bản nháp gọi `ToolSearcher` khi công cụ này không có trong danh sách hiện tại. Tổng cộng 1.729/2.601 bản nháp expert (66,5%). Tách riêng hai mẫu lỗi này khỏi trường hợp gọi đúng tên nhưng sai đối số. Một bản nháp có thể được sửa trước khi thực thi.
- Với hai nhóm lỗi trên, tỷ lệ Nemotron chọn ESCALATE lần lượt là 124/539 (23,0%), 178/596 (29,9%) và 134/594 (22,6%). Số hành động vẫn mang hai lỗi khi gửi vào môi trường lần lượt là 133, 129 và 135. Progress đi kèm nhiều lượt review hơn và ít nhiệm vụ dừng do lặp hơn. Không có bằng chứng đủ để kết luận quan hệ nhân quả giữa các thay đổi này.
- Mask kích hoạt 125 lần trên 54 nhiệm vụ. Nemotron chọn binder 74 lần, proposer 38, verifier 4 và STOP 9. Trên `T1-3434`, Progress dừng do lặp. Bản có mask đổi expert và cuối cùng gọi được `cancel_consultation` rồi Finish. Trên `T3-1126`, Progress gọi đủ API nhưng hết lượt sinh trước khi trả lời. Bản có mask dừng khi chưa gọi được `GetHealthcareProviderDetails`.
- Nếu ưu tiên bao phủ, nên giữ Progress làm ứng viên chính. Nếu ưu tiên số lượt sinh, có thể giữ Mask làm biến thể tiết kiệm. Trước khi diễn giải kết quả trên 242 nhiệm vụ, cần lưu ý các lỗi sao chép tên minh họa từ định dạng prompt. Giao thức và dữ liệu đã được giữ nguyên trong suốt đợt chạy này.

## Chuyển gói, chi phí và kiểm chứng

Đợt chạy 19/12/2026 từ 03:37 đến 04:32 UTC. OpenRouter xác nhận hết 1.000/1.000 lượt lúc 04:28:04 UTC. Có 1.000 phản hồi Nemotron miễn phí qua Nvidia và 3.488 phản hồi trả phí qua DeepInfra. Cả hai trả về `nvidia/nemotron-3.5-decision-8b-20261208`. Cùng mã phiên bản không bảo đảm hai dịch vụ suy luận giống hệt nhau. Có 16 lần yêu cầu phải thử lại, 7.652 phản hồi dùng được và 300 lượt nhiệm vụ hoàn tất.

Có 13 nhiệm vụ dùng hoàn toàn gói miễn phí ở cả ba cấu hình, 10 nhiệm vụ dùng cả hai gói và 77 nhiệm vụ chỉ dùng gói trả phí. Trên 77 nhiệm vụ sau, Progress thắng 13 thua 3 so với gốc, Progress và Mask thắng 15 thua 5 so với gốc. Thêm Mask so với Progress thắng 5 thua 5. Các nhóm phụ thuộc vào thứ tự chạy và cấp độ. Không dùng chúng để so sánh hiệu năng giữa nhà cung cấp.

Tổng chi phí thực tế **0,438135 USD**, gồm 0,191456 USD cho Nemotron và 0,246679 USD cho expert cùng reviewer. Ba cấu hình nhận 376, 265 và 359 quyết định miễn phí. Ước tính chi phí nếu trả phí toàn bộ bằng cách tính thêm 1.352.852 token đầu vào miễn phí theo đơn giá quan sát trên 3.488 quyết định trả phí (0,042 USD/triệu token). Tổng khi đó là 0,494955 USD, cao hơn khoảng 0,05682 USD, giả định giữ nguyên mọi phản hồi.

[Chương trình chạy](../../../scripts/run_apibank_nemotron.py) lưu riêng nhật ký từng nhiệm vụ và khóa mã băm. [Chương trình kiểm tra](../../../scripts/report_apibank_nemotron.py) phát lại ngoại tuyến cả 300 lượt, kiểm tra đầu vào của mỗi yêu cầu, lựa chọn, hành động, kết quả, chi phí và mã băm. Tất cả đều khớp. Kiểm tra tính tái lập của nhật ký không thay thế thẩm định ngữ nghĩa. Từ thư mục routerlab, dùng môi trường API-Bank với PYTHONPATH gồm src và scripts. Lệnh `python scripts/report_apibank_nemotron.py` chỉ đọc nhật ký cục bộ rồi xuất bảng, không gọi dịch vụ.

[Tổng hợp](summary.csv) · [Từng nhiệm vụ](episodes.csv) · [Các cặp thay đổi](paired.csv) · [Đối chiếu theo gói](by_tier.csv) · [Nhà cung cấp](providers.csv) · [Mã băm](locked.json)
