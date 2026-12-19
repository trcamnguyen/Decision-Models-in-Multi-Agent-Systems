# Lợi thế của định tuyến động trong hệ đa tác tử dùng mô hình ngôn ngữ nhỏ trên API-Bank

**Kết quả chính.** Trên 242 nhiệm vụ, hệ định tuyến động không dùng phản hồi từ mô hình lớn hoàn thành thêm 25 nhiệm vụ so với một tác tử đơn. Khi thay đối chứng bằng một hệ hai tác tử chạy theo thứ tự cố định, mức chênh lệch thu hẹp còn 8 nhiệm vụ và chưa đạt ý nghĩa thống kê. Cấu hình Jev-LiteMAS có cơ chế yêu cầu phản hồi đạt kết quả cao nhất, hoàn thành thêm 19 nhiệm vụ so với hệ cố định. Như vậy, bằng chứng về lợi thế của định tuyến động phụ thuộc vào cả đối chứng và cơ chế phối hợp được sử dụng.

## 1. Câu hỏi nghiên cứu

Khi các tác tử cùng sử dụng một mô hình ngôn ngữ nhỏ (SLM), việc chọn tác tử tiếp theo dựa trên trạng thái hiện tại có giúp hệ thống hoàn thành nhiều nhiệm vụ hơn không? Hai đối chứng trả lời hai phần khác nhau của câu hỏi này.

- **Single Agent** cho biết hệ thống phối hợp có cải thiện kết quả so với một tác tử được phép tự thực hiện nhiều bước hay không.
- **Fixed** đã có bước kiểm tra bản nháp. So sánh với Fixed giúp đánh giá giá trị bổ sung của việc thay đổi cách phối hợp theo từng tình huống.

Hai hệ động đều sử dụng **Jev 1.14** để ra quyết định. Việc giữ nguyên mô hình quyết định giới hạn kết luận của phần này ở chiến lược điều phối trong cấu hình đã thử nghiệm. So sánh các mô hình quyết định thuộc giai đoạn nghiên cứu tiếp theo.

## 2. Thiết kế thực nghiệm

### Dữ liệu và cách chấm

Nghiên cứu sử dụng [242 nhiệm vụ đã sàng lọc](../../manifests/apibank_etp_s42_242.json) từ [API-Bank](https://github.com/AlibabaResearch/DAMO-ConvAI/tree/faf754671f5b850e1b4d1ff870db37a6a2480df6/api-bank). Mỗi nhiệm vụ có cùng yêu cầu, công cụ và trạng thái ban đầu ở mọi cấu hình. Các lượt người dùng được gộp theo thứ tự, bao gồm thông tin đã làm rõ. Tác tử chỉ thấy lịch sử do hệ thống của mình tạo ra. Ở L1, hệ thống nhận sẵn mô tả công cụ liên quan. L2 và L3 bắt đầu với công cụ tìm kiếm API. Thiết kế này đo khả năng thực hiện yêu cầu đã đủ thông tin trong môi trường mô phỏng.

**End Task Pass (ETP)** là tỷ lệ nhiệm vụ đáp ứng toàn bộ yêu cầu. Mỗi nhiệm vụ đóng góp một phiếu. Sau khi khóa nhật ký thực thi, người chấm đối chiếu yêu cầu, các thao tác thành công, trạng thái và câu trả lời đã giao theo [quy tắc ETP](../../docs/APIBANK_ETP_V1_VI.md). Ví dụ, tác tử tuyên bố đã đặt lịch nhưng không ghi được lịch sẽ trượt. Một yêu cầu thuần thay đổi trạng thái có thể đạt dù thiếu câu trả lời cuối nếu hậu điều kiện được xác minh và không có thao tác ghi sai. Nhiệm vụ hỗn hợp phải đạt cả phần thao tác lẫn phần trả lời.

Tập ban đầu có 164 nhiệm vụ. Thêm 78 nhiệm vụ sau thẩm định, gồm 37 trường hợp gặp hạn chế của bộ chấm từng lời gọi, 8 trường hợp từ điển hoặc dịch thuật và 33 trường hợp có thể đánh giá theo kết quả cuối. Bộ chấm từng lời gọi chỉ là chỉ số phụ cho 164 nhiệm vụ ban đầu. Nó không tham gia điều phối. Tất cả nhiệm vụ hết ngân sách, lặp hoặc trả lời sai đều nằm trong mẫu số. Đây là giao thức nghiên cứu riêng, khác cách dự đoán lời gọi tiếp theo trên lịch sử tham chiếu.

### Các cấu hình

Cả ba vai trò đề xuất (*proposer*), điền tham số (*binder*) và kiểm tra (*verifier*) đều dùng Qwen3.5-9B với chỉ dẫn riêng. Thiết kế lấy cảm hứng từ [Jev-LiteMAS](../../../Jev-LiteMAS.pdf). Việc lựa chọn SLM, phân vai và chuyển sang đánh giá cả nhiệm vụ là các quyết định triển khai của khóa luận.

| Cấu hình | Cách chọn hành động | Tối đa hành động | Tối đa lượt sinh |
|---|---|---:|---:|
| Single Agent | Tác tử đề xuất trực tiếp hành động tiếp theo | 30 | 30 |
| Fixed | Đề xuất rồi kiểm tra ở mỗi bước | 10 | 20 |
| Jev Routing-only | Jev chọn tiếp một vai trò hoặc chốt bản nháp | 10 | 30 |
| Jev-LiteMAS | Jev sàng lọc bản nháp, có thể yêu cầu phản hồi rồi tiếp tục định tuyến | 10 | 30 |

Ở hai hệ động, mỗi hành động bắt đầu từ tác tử đề xuất và dùng tối đa 6 lượt sinh. Quyết định `STOP` chốt một hành động để thực thi. `Finish` chuyển câu trả lời đến người dùng và kết thúc nhiệm vụ. Việc lặp cùng lời gọi ba lần liên tiếp có thể kết thúc sớm. Trong LiteMAS, khi Jev chọn `ESCALATE`, DeepSeek V4.1 Flash 1214 kiểm tra bản nháp. Nếu nhận `REVISE`, chính tác giả sửa rồi gửi lại để sàng lọc. Lượt kiểm tra này được tính vào ngân sách sinh. Các quyết định của Jev được tính riêng.

Single Agent 30 bước là đối chứng chính vì có cùng trần lượt sinh với hai hệ động. Nó được phép thực hiện nhiều hành động môi trường hơn. Fixed có cùng trần hành động với hai hệ động nhưng ít lượt sinh hơn. Vì vậy, các so sánh đo hiệu quả của cấu hình hoàn chỉnh, chưa cô lập tác động của định tuyến khi giữ nguyên mọi tài nguyên.

## 3. Kết quả

### 3.1. Tỷ lệ hoàn thành và chi phí

| Phương pháp | Đạt / 242 | ETP | Lượt sinh / nhiệm vụ | Quyết định Jev / nhiệm vụ | Tổng phí ghi nhận (USD) |
|---|---:|---:|---:|---:|---:|
| Single Agent | 141 | 58,26% | 4,10 | 0 | 0,0541 |
| Fixed | 158 | 65,29% | 8,51 | 0 | 0,1692 |
| Jev Routing-only | 166 | 68,60% | 13,79 | 12,14 | 0,4955 |
| **Jev-LiteMAS** | **177** | **73,14%** | **13,05** | **23,67** | **0,6434** |

Nguồn số liệu là [thống kê tổng hợp](summary.csv) và [kết quả từng nhiệm vụ](paired.csv). Tính trên 242 nhiệm vụ, LiteMAS đạt thêm 36 nhiệm vụ so với Single Agent và 19 so với Fixed. Phí ghi nhận tương ứng khoảng 11,9 lần Single Agent và 3,8 lần Fixed. Số lượt sinh trung bình của LiteMAS thấp hơn Routing-only, song mỗi bản nháp còn qua bước sàng lọc nên số quyết định cao hơn đáng kể. Chi phí gồm các lượt có dữ liệu sử dụng, có thể thiếu phí thử lại. Nhà cung cấp qua OpenRouter thay đổi giữa các đợt. Tỷ lệ chi phí mô tả lần chạy này, không phải đơn giá cố định.

### 3.2. Kiểm định trên cùng nhiệm vụ

Mỗi cặp có 242 quan sát ghép theo mã nhiệm vụ. “Thắng” nghĩa là chỉ hệ động đạt, “thua” nghĩa là chỉ đối chứng đạt. Chênh lệch ETP bằng số thắng trừ số thua chia cho 242, nhân 100. Dùng McNemar chính xác hai phía và hiệu chỉnh Holm cho bốn so sánh với đối chứng. Khoảng tin cậy 95% riêng từng cặp được tính bằng 100.000 lần lấy mẫu lại theo nhiệm vụ, seed 42.

| Hệ động | Đối chứng | Thắng / thua | Chênh lệch ETP (điểm %) | Khoảng tin cậy 95% | p sau Holm |
|---|---|---:|---:|---:|---:|
| Routing-only | Single Agent | 32 / 7 | +10,33 | [5,37 đến 15,29] | 0,000211 |
| Routing-only | Fixed | 19 / 11 | +3,31 | [−1,24 đến 7,85] | 0,2005 |
| LiteMAS | Single Agent | 44 / 8 | +14,88 | [9,50 đến 20,66] | 0,00000162 |
| LiteMAS | Fixed | 29 / 10 | +7,85 | [2,89 đến 12,81] | 0,00676 |

**So với Single Agent**, cả hai hệ động đều có lợi thế ở ngưỡng 5%. **So với Fixed**, chỉ LiteMAS vượt ngưỡng này. Routing-only có 19 lần thắng nhưng cũng có 11 lần thua. Khoảng ước lượng của nó vẫn bao gồm khả năng kém Fixed một phần nhỏ.

Các nhiệm vụ dùng chung bộ API có thể tương quan. Kiểm tra độ nhạy bằng cách đổi dấu đồng thời chênh lệch trong mỗi nhóm trong số 73 nhóm API tham chiếu, bỏ qua ToolSearcher và GetUserToken, cho cùng kết luận. Giá trị p sau Holm theo thứ tự bảng là 0,00165, 0,2215, 0,00000913 và 0,00835. Xem [bảng kiểm định](comparisons.csv) và [mã phân tích](analyze.py). Bốn so sánh được nhóm ở bước phân tích này. Các phân tích phụ dưới đây mang tính thăm dò.

### 3.3. Lợi thế tập trung ở đâu?

| Phân nhóm | Số nhiệm vụ | Single Agent | Fixed | Routing-only | LiteMAS |
|---|---:|---:|---:|---:|---:|
| L1 · Có sẵn mô tả công cụ | 161 | 101 | 111 | 120 | **125** |
| L2 · Tìm công cụ | 41 | 27 | **31** | 29 | 30 |
| L3 · Tìm công cụ và phối hợp nhiều bước | 40 | 13 | 16 | 17 | **22** |
| Thuần thay đổi trạng thái | 115 | 79 | 81 | **87** | **87** |
| Tra cứu | 104 | 60 | 74 | 76 | **83** |
| Hỗn hợp | 23 | 2 | 3 | 3 | **7** |

Các ô là số nhiệm vụ đạt. Ba dòng đầu phân theo cấp độ, ba dòng sau phân theo loại yêu cầu trên cùng 242 nhiệm vụ.

- **Routing-only so với Fixed.** Trong 8 nhiệm vụ tăng ròng, 6 đến từ nhóm thay đổi trạng thái và 2 từ tra cứu. Nhóm hỗn hợp không tăng. Ở L2, Fixed đạt nhiều hơn cả hai hệ động.
- **LiteMAS so với Routing-only.** Toàn bộ mức tăng ròng 11 nhiệm vụ nằm ở tra cứu (+7) và hỗn hợp (+4). Hai hệ cùng đạt 87 nhiệm vụ thuần thay đổi trạng thái. Với yêu cầu hỗn hợp, LiteMAS vẫn trượt 16/23 nhiệm vụ.
- **L3 cần được diễn giải thận trọng.** Ba trong năm nhiệm vụ tăng ròng của LiteMAS so với Routing-only ở L3 đến từ cùng nhóm tìm nhà hàng. Công cụ mô phỏng có thể trả địa điểm ngoài bán kính, nên quy tắc chấm yêu cầu lọc đúng hoặc nêu rõ không thể xác nhận khoảng cách. Chỉ 40 nhiệm vụ L3 và một số mẫu dùng chung khuôn yêu cầu.

## 4. Bằng chứng từ quá trình thực thi

### 4.1. Định tuyến động không có phản hồi từ mô hình lớn

Routing-only có thể chốt sớm hoặc yêu cầu tạo bản nháp khác. Trong 965 hành động, Jev chọn dừng ngay sau bản nháp đầu ở 275 hành động. Ở 200 hành động, lời gọi được thực thi khác bản nháp đầu về văn bản. Thay đổi văn bản chưa chắc thay đổi ngữ nghĩa hay sửa đúng lỗi.

Tại **L1-181**, người dùng cần xóa báo thức và thêm lịch. Single Agent lặp yêu cầu tìm công cụ không khả dụng. Fixed lấy được thông tin xác thực nhưng không xóa được báo thức. Ở hai bước của Routing-only, tác tử đề xuất tiếp tục chọn tìm công cụ, sau đó Jev chuyển sang tác tử điền tham số. Hệ thống thực thi thành công lần lượt `DeleteAlarm` và `AddAgenda`. Đây là một trường hợp chuyển vai giúp hoàn thành cả hai thao tác.

Tuy vậy, chỉ 90/242 nhiệm vụ Routing-only có gọi tác tử điền tham số hoặc kiểm tra. Trong 19 nhiệm vụ thắng Fixed, 9 nhiệm vụ chỉ dùng vai trò đề xuất. Một phần lợi thế quan sát được có thể đến từ việc cho cùng tác tử thử lại hoặc dừng đúng lúc. Chưa thể quy toàn bộ chênh lệch cho chuyên môn hóa tác tử.

### 4.2. Phản hồi chọn lọc trong Jev-LiteMAS

Jev sàng lọc 3.075 bản nháp và chọn chuyển kiểm tra 90 lần (2,93%). Có 84 lượt kiểm tra thực sự trên 46 nhiệm vụ, trong đó 77 lượt yêu cầu sửa và 7 lượt chấp nhận. Sáu lượt chuyển còn lại không đủ ngân sách để gọi mô hình kiểm tra. Trên 44 nhiệm vụ, ít nhất một bản nháp đã thay đổi ngay sau yêu cầu sửa.

Tại **L3-126**, người dùng cần tổng số lượt thích của các bài đăng. Ba cấu hình còn lại đều trả lời sau bước tìm công cụ mà chưa xác minh đủ dữ liệu. Trong LiteMAS, mô hình kiểm tra phát hiện bản nháp lặp lại truy vấn tìm công cụ đã thực thi. Tác tử sửa từ khóa, sau đó tác tử điền tham số lần lượt tạo lời gọi lấy lượt thích cho ba bài đăng. Câu trả lời cuối có đủ căn cứ cho tổng 60.

So với Routing-only, LiteMAS thắng riêng 19 nhiệm vụ và thua riêng 8 nhiệm vụ, tăng 4,55 điểm phần trăm. Trong 19 lần thắng, 11 lần có thay đổi bản nháp sau phản hồi và 8 lần không gọi mô hình kiểm tra. Kiểm định McNemar hai phía cho **p = 0,0522** trước hiệu chỉnh, kiểm tra theo nhóm API cho p = 0,0793. Chưa đủ bằng chứng ở ngưỡng 5% để kết luận phản hồi làm tăng ETP một cách độc lập. Việc bật LiteMAS đồng thời thay đổi sàng lọc, cơ hội sửa, cách sử dụng ngân sách và lịch sử mà Jev quan sát. Các nhiệm vụ được chuyển kiểm tra cũng không được chọn ngẫu nhiên.

### 4.3. Khi điều phối làm tăng chi phí hoặc mất cơ hội hoàn thành

Ở **L1-043**, Single Agent, Fixed và Routing-only đều sửa báo thức và thêm lịch thành công. LiteMAS dành nhiều lượt sinh cho các bản nháp sửa báo thức. Sau khi sửa được báo thức, hệ thống hết ngân sách trước khi thêm lịch. Ở **L1-082**, cả hai hệ động đều thiếu thao tác thêm lịch, trong khi hai đối chứng hoàn thành được yêu cầu.

Số nhiệm vụ dừng do lặp lần lượt là 75, 49, 30 và 15 theo thứ tự của bảng kết quả. Tuy nhiên, 25 nhiệm vụ Routing-only và 18 nhiệm vụ LiteMAS dừng do hết lượt sinh. Có trường hợp trạng thái đã đúng khi hệ thống dừng, vì vậy lý do dừng không thay thế điểm ETP. Các mã ví dụ có thể tra trong [bảng bằng chứng theo nhiệm vụ](episodes.csv).

## 5. Độ tin cậy và giới hạn

**Ngân sách của Single Agent.** Với trần 10 bước, Single Agent đạt 138/242. Khi chạy lại toàn bộ với 30 bước, 8 nhiệm vụ chuyển sang đạt và 5 chuyển sang trượt (p = 0,581). Chỉ 6 nhiệm vụ vượt 10 bước và cả 8 nhiệm vụ mới đạt đều hoàn thành trong 10 bước đầu. Việc tăng trần chưa giải thích được khoảng cách với các hệ động. Vì số bước còn lại hiện trong đầu vào và nhà cung cấp thay đổi, hai lần chạy có thể khác nhau ngay từ đầu.

**Độ nhạy với việc bổ sung dữ liệu.** Trên riêng 164 nhiệm vụ ban đầu, Single Agent, Fixed, Routing-only và LiteMAS lần lượt đạt 103, 115, 123 và 127 nhiệm vụ. Trên 78 nhiệm vụ bổ sung, kết quả tương ứng là 38, 43, 43 và 50. Lợi thế ròng của Routing-only trước Fixed chỉ xuất hiện trên phần ban đầu. Tám nhiệm vụ dùng dịch vụ trực tuyến đều đạt ở cả bốn cấu hình.

**Giới hạn diễn giải.** Đây là tập đã qua sàng lọc và có sử dụng lại nhiệm vụ phát triển. Mỗi cấu hình có một lần chạy hoàn chỉnh cho từng nhiệm vụ. Khoảng tin cậy phản ánh biến thiên khi lấy mẫu lại nhiệm vụ, chưa bao gồm biến thiên giữa các lần sinh. Các trường hợp cần đọc nội dung được AI phân xử sau chạy, chưa có đánh giá độc lập của con người. Dữ liệu công bố cho phép tính lại các kết quả thống kê từ nhãn ETP và đối chiếu số đếm. Để chấm lại độc lập từng câu trả lời cần nhật ký đầy đủ.

## 6. Kết luận cho khóa luận

Với Qwen3.5-9B làm mô hình thực thi và Jev 1.14 điều phối, cả hai hệ động có tỷ lệ hoàn thành cao hơn tác tử đơn, ngay cả khi tác tử đơn được phép sinh tối đa 30 lần. Đối chứng Fixed cho thấy một chuỗi kiểm tra đơn giản cũng có thể thu hẹp đáng kể khoảng cách. Trong hai hệ động, chỉ Jev-LiteMAS cho thấy cải thiện có ý nghĩa thống kê so với cả hai đối chứng, đổi lại chi phí cao hơn. Kết quả ủng hộ việc nghiên cứu tiếp cách chọn thời điểm dừng, đổi vai và yêu cầu phản hồi, đồng thời để ngỏ mức đóng góp riêng của từng cơ chế và khả năng khái quát sang mô hình quyết định khác.

[Hướng dẫn kiểm tra kết quả và chạy lại](../../APIBANK_VI.md) · [Mã điều phối](../../src/routerlab/apibank/workflow.py) · [Ngân sách](../../src/routerlab/apibank/etp30.py) · [Kiểm định bộ chấm phụ](../../docs/APIBANK_SCORER_AUDIT_VI.md)
