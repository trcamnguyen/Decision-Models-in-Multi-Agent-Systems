# Tái dựng Jev-LiteMAS trên API-Bank với expert SLM

> Tài liệu giai đoạn trước. Xem [báo cáo ETP trên 242 nhiệm vụ](../reports/apibank/README.md) và [hướng dẫn hiện tại](../APIBANK_VI.md). Một số tệp kết quả trung gian chỉ lưu trong kho nội bộ.

> Giao thức gốc dưới đây mô tả bản smoke đầu tiên. Từ sau [kiểm định scorer](APIBANK_SCORER_AUDIT_VI.md), mặc định dùng validated-v1, 123 episode và 347 điểm. Scorer này có quy tắc riêng, các ca chờ duyệt chưa có điểm cuối.

## Câu hỏi

Với cùng Qwen3.5-9B và cùng lịch sử, quyết định chuyển expert hoặc dừng của Jev có cải thiện dự đoán lần gọi API kế tiếp so với một expert và chuỗi cố định không? Tách tác dụng của review bằng cùng pool và cùng router khi tắt review.

## Căn cứ và giới hạn

- [Wang và cộng sự, Jev-LiteMAS, arXiv v1](https://arxiv.org/html/2610.21411v1), §4.2–4.3, §5.1, bảng 2, 5 và Algorithm 1. Bản PDF trong workspace đặt giao thức ở C.3 và thuật toán ở D, HTML ở D.3 và E. Paper dùng DeepSeek-V4-Flash hoặc GPT-5 để sinh, Qwen3-1.7B là baseline định tuyến. Mốc 66,29% ở bảng 2 dùng 445 điểm. Bài báo không cung cấp trong các mục này danh sách ID, prompt chi tiết, cách chia level hay ánh xạ expert đủ để khôi phục nguyên thí nghiệm.
- Bản τ² (lưu riêng) dùng hai DecisionContract, phản hồi riêng về đúng tác giả rồi sàng lọc lại. Giữ cơ chế đó và reviewer DeepSeek V4.1 Flash 1214. Bỏ simulator, caller và phân miền dịch vụ của τ². Dùng state machine Python của RouterLab thay AutoGen. Mỗi dự đoán là một workflow độc lập vì có sẵn prefix chuẩn.
- [API-Bank](https://github.com/AlibabaResearch/DAMO-ConvAI/tree/faf754671f5b850e1b4d1ff870db37a6a2480df6/api-bank) và [test-data](https://huggingface.co/datasets/liminghao1630/API-Bank/tree/12e8158b7628c168f07e8f31fbbe3445e99f44cf/test-data). Dùng từng vị trí API đúng một lần. Sample.from_chat_history còn sinh mẫu ngay sau API, có thể trùng vị trí khi hai API liên tiếp. Level 1–2 có 508 vị trí trong 264 file, tối đa 378 vị trí trong 150 file. Không đủ căn cứ suy ra mẫu gốc.

## Mẫu tự đề xuất, khóa trước inference

Lấy toàn bộ 50 episode Level 3 để giữ phần tìm công cụ và phụ thuộc nhiều bước. Với Level 1–2, sắp đường dẫn POSIX rồi random.Random(42).sample 100 episode có API, loại cả episode cần Dictionary hoặc Translate do truy cập dịch vụ ngoài dễ thay đổi. Lưu ID, số điểm và SHA-256. Không bù bằng lặp điểm. Smoke lấy episode đầu của mỗi level trong manifest. Đây là mẫu phát triển, smoke nằm trong mẫu 150.

- L1 như evaluator.py, cung cấp tập schema của episode, sắp tên. Đây là thông tin đặc quyền của chế độ given-desc, đôi lúc lộ luôn tên khi chỉ có một API. Báo riêng từng level.
- L2 chỉ cung cấp ToolSearcher và prefix. L3 dùng requirement và các API cùng kết quả đã có trước vị trí hiện tại, khởi đầu chỉ có schema ToolSearcher. Tách registry lv3_apis. Không đưa response cuối, ID, số bước còn lại của hội thoại, nhãn, DB, kết quả chấm hoặc API tương lai vào state. Không nối dự đoán sang điểm kế.
- Đầu ra duy nhất là [ApiName(key='value', ...)]. Parse bằng api_call_extraction, so tên, thực thi với ToolManager mới, gọi check_api_call_correctness đúng API. L3 chuẩn hóa từ khóa theo lv3_evaluator. Mỗi checker có quy tắc riêng. Không thay bằng exact match hay LLM judge. Kiểm tra lại bằng chính các lời gọi tham chiếu, công bố mọi sai khác.

## Pool và ngân sách đề xuất

Chọn qwen/qwen3.5-9b qua OpenRouter cho cả ba expert. Đây là SLM đã có tiền lệ trong pilot Telecom (lưu riêng), cho phép giữ nguyên năng lực và chỉ thay vai. Qwen3.5-2B trên Modal như τ² là đối chứng giảm kích thước về sau. Reviewer dùng model mạnh độc lập, vì vậy cấu hình chính là hệ lai.

| Vai | Trách nhiệm | Đầu ra |
|---|---|---|
| proposer | Đọc ý định, tìm công cụ khi thiếu schema, chọn thao tác kế tiếp | Một lời gọi hoàn chỉnh |
| binder | Đối chiếu schema với nguồn từng giá trị, thời gian, token, kiểu và trường tùy chọn | Đề xuất thay thế đầy đủ |
| verifier | Kiểm tra thứ tự, thao tác đã làm, đối tượng, tham số, giữ nguyên nếu đúng | Đề xuất cuối có thể dùng trực tiếp |

Mọi expert thấy cùng bằng chứng và các bản nháp trước. Verifier là expert được router chọn. Reviewer chỉ trả verdict và feedback khi Jev yêu cầu. Không thực thi bản nháp trong vòng lặp. Không cho expert biết kết quả checker.

1. Khởi tạo proposer theo Algorithm 1. Jev typesafe/jev-1.13 sàng lọc từng đề xuất do cả đọc và ghi đều là đáp án được chấm.
2. PASS mở lại routing. ESCALATE gửi cùng bằng chứng cho reviewer. ACCEPT mở lại routing. REVISE trả feedback về chính tác giả, tối đa hai lần sửa liên tiếp, sàng lọc lại từ đầu. Không dùng bản bị bác.
3. Jev chọn tiếp một trong ba vai hoặc STOP trên lịch sử thực tế. STOP chốt ứng viên đã duyệt gần nhất. Khi cạn ngân sách hoặc quá số lần sửa, chỉ xuất ứng viên từng được duyệt gần nhất, nếu chưa có thì tính sai. Ghi lý do riêng. Chọn B=6 lần sinh mỗi điểm theo dải thí nghiệm bảng 5, gồm cả sửa và review. Quy ước mỗi điểm là lựa chọn tái dựng. Không suy ra B từ số call trung bình của paper.
4. Đối chứng single dùng proposer một lần. fixed chạy proposer → verifier → STOP. route_only dùng Jev chuyển vai, tắt screening. Cả bốn chung schema, generator, cách parse và scorer. Ghi biến thể và hash trước chạy. Không tự động đổi model khi lỗi.

## Phép đo

Strict ACC = tổng điểm đúng / tổng điểm dự kiến khi đã chấm đủ. Khi thiếu, báo coverage và ACC trên điểm đã chấm riêng. Output sai định dạng, verdict reviewer sai hoặc không còn ứng viên đều là kết quả mô hình. Lỗi dịch vụ, dependency hay checker ngoài dự kiến phải được ghi riêng và có thể tiếp tục. Tổng hợp số call, token input/output, chi phí provider và thời gian theo episode hoàn chỉnh, tách Jev khỏi expert và reviewer. Không gán chi phí thiếu bằng 0. So cặp trên cùng ID, xem cả thắng và thua. Khi suy luận cần bootstrap theo episode vì các prefix cùng hội thoại phụ thuộc nhau. Smoke chỉ kiểm tra luồng.
