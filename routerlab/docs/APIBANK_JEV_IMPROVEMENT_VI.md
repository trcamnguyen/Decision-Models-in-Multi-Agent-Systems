# Đề xuất cải tiến Jev-LiteMAS cho khóa luận

> Bản thiết kế ban đầu. [Phiên bản đã triển khai và dự toán Train-100](../reports/apibank/TRAIN100_PROGRESS_VI.md) chỉ bổ sung Progress Features và Dynamic Action Masking. Jev vẫn quyết định STOP khi có lựa chọn này. Chưa áp dụng chốt sớm tự động hoặc thay đổi xử lý khi hết ngân sách.

**Định tuyến dựa trên khả năng thực thi của bản nháp lặp trong hệ đa tác tử dùng SLM**

Câu hỏi nghiên cứu là liệu một lớp kiểm tra cục bộ có thể giúp mô hình quyết định chọn giữa chốt sớm, chuyển vai và yêu cầu phản hồi, qua đó giảm số lượt sinh lãng phí mà vẫn giữ được tỷ lệ hoàn thành nhiệm vụ hay không.

## 1. Khoảng trống và phạm vi đóng góp

Algorithm 1 của [Jev-LiteMAS](https://github.com/trcamnguyen/Decision-Models-in-Multi-Agent-Systems/blob/main/Jev-LiteMAS.pdf) đã có sàng lọc, phản hồi, sửa lỗi, tập hành động hợp lệ và giới hạn tài nguyên. [Magentic-One](https://arxiv.org/abs/2411.04468) đã theo dõi tiến độ và lập lại kế hoạch. [Nghiên cứu về lãng phí tính toán trong MAS](https://arxiv.org/abs/2606.01365) cũng đề cập tín hiệu lặp và áp lực ngân sách. Vì vậy, chỉ phát hiện lặp hoặc thêm điều kiện dừng khó tạo thành luận điểm mới đủ chặt.

Đóng góp đề xuất của khóa luận là **thiết kế và đánh giá một quy tắc điều chỉnh tập hành động ngay trong vòng tạo bản nháp**. Quy tắc kết hợp hai tín hiệu có sẵn trước thực thi, gồm việc tác giả lặp lại bản nháp đã qua sàng lọc và khả năng gọi được công cụ theo trạng thái hiện tại. Cùng tín hiệu lặp dẫn đến hai cách xử lý khác nhau tùy loại lỗi. Quy tắc không đòi huấn luyện và có thể đặt trước các decision model khác nhau. Chưa có cơ sở khẳng định đây là phương pháp đầu tiên trong toàn bộ nghiên cứu liên quan.

## 2. Động cơ thực nghiệm

Phân tích [nhật ký đã khóa](../reports/apibank/episodes.csv) bằng [script chẩn đoán](../scripts/audit_apibank_draft_loops.py). Trong mỗi bước, chỉ xét cặp đầu tiên thỏa cả ba điều kiện gồm cùng tác giả, hai bản nháp kề nhau trùng nguyên văn sau khi bỏ khoảng trắng đầu cuối và cả hai đã được phát hành qua sàng lọc. Các bản nháp đều chưa thực thi. Kiểm tra định dạng, sự hiện diện của công cụ, tên và kiểu đối số dựa trên trạng thái nhìn thấy trước bước. Một ứng viên qua kiểm tra sơ bộ vẫn có thể sai ý định, thiếu trường hoặc vi phạm điều kiện nghiệp vụ.

| Loại bản nháp lặp đầu tiên | Bước LiteMAS | Router chọn lại cùng vai ngay sau đó | Lệnh chốt khác bản lặp | Số bản nháp tiếp theo |
|---|---:|---:|---:|---:|
| Không đúng định dạng | 68 | 57 | 4 | 184 |
| Công cụ chưa khả dụng | 119 | 113 | 28 | 405 |
| Sai tên hoặc kiểu đối số | 32 | 29 | 1 | 89 |
| Lệnh công cụ qua kiểm tra sơ bộ | 165 | 127 | 3 | 406 |
| Finish đúng định dạng | 113 | 80 | 1 | 256 |
| **Tổng** | **497** | **406** | **37** | **1.340** |

Trong 953 bước trên 242 nhiệm vụ, 497 bước có dạng lặp này, trải trên 195 nhiệm vụ. Với 219 bước phát hiện lỗi, 199 lần router tiếp tục chọn cùng tác giả. Trong 165 bước có lời gọi công cụ qua kiểm tra, chỉ 3 lời gọi cuối khác bản lặp. Hiện tượng cũng xuất hiện ở Routing-only với 601/965 bước. 1.340 là số bản nháp quan sát được sau khi lặp, không phải số lượt chắc chắn tiết kiệm. Dừng ngay khi lặp có thể bỏ mất cơ hội sửa lỗi, đặc biệt khi công cụ chưa khả dụng.

## 3. Phiên bản đầu tiên nên thử

Giữ Qwen3.5-9B cho ba vai, Jev 1.14 điều phối và DeepSeek V4.1 Flash 1214 kiểm tra theo yêu cầu. Giữ trần 10 hành động môi trường, 30 lượt sinh mỗi nhiệm vụ và 6 lượt sinh mỗi hành động. Các lượt sửa và kiểm tra đều tính vào ngân sách như cũ.

1. **Theo dõi nội bộ từng hành động.** Đặt điểm can thiệp sau khi bản nháp được chấp nhận và trước quyết định chuyển vai trong [workflow.predict](../src/routerlab/apibank/workflow.py). Chỉ kích hoạt một lần trong mỗi hành động, với tiêu chí lặp đúng như mục 2. Đặt lại bộ nhớ khi môi trường trả quan sát mới. Giữ nguyên quy tắc dừng sau ba lần thực thi lặp của harness.
2. **Nếu phát hiện lỗi chắc chắn**, không cho chốt bản lỗi hoặc tiếp tục chọn tác giả vừa lặp ở quyết định kế tiếp. Router chọn một trong hai vai còn lại. Gửi kèm loại lỗi và trường bị sai suy ra từ schema công khai. Ví dụ, nếu ToolSearcher chưa được cấp ở L1 thì thông báo công cụ chưa khả dụng, không gợi ý API đích. Bản sửa phải đi qua sàng lọc như cũ. Nếu cạn ngân sách chỉ dùng bản đã được chấp nhận trước đó và qua kiểm tra, nếu không có thì ghi nhận không phát hành được hành động.
3. **Nếu là lệnh đọc qua kiểm tra sơ bộ**, chỉ chốt sớm khi lệnh chưa từng thất bại hoặc thực thi thành công với cùng tham số trong lịch sử quan sát hiện tại. Chỉ cho phép công cụ được xác định rõ là đọc theo mô tả công khai đã khóa trước thử nghiệm, gồm ToolSearcher. Nếu không chắc về tác dụng phụ, giữ định tuyến gốc. Không chốt sớm thao tác ghi hoặc Finish chỉ vì chúng lặp.
4. **Giữ cơ chế phản hồi của LiteMAS.** Không thay quyết định của reviewer, không tăng lượt gọi reviewer theo quy tắc cứng. Ghi lại lý do can thiệp, tập vai hợp lệ, số lượt sinh còn lại, bản nháp trước và sau, và kết quả thực thi. Không truy cập ID, câu trả lời mẫu, fixture, checker hoặc trạng thái DB ẩn trong chính sách.

Điểm can thiệp nằm trong điều phối. Tách module mới và bật bằng cấu hình riêng để có thể chạy đối chứng gốc nguyên vẹn. [Backend hiện tại](../src/routerlab/apibank/episode.py) thay contract bằng ROUTE cố định. Khi triển khai cần truyền đúng tập vai hợp lệ đến adapter thực sự gọi mô hình và kiểm tra log lựa chọn, tránh chỉ đổi danh sách ở mức prompt. Nếu giao diện chỉ hỗ trợ tập nhãn cố định, chọn từ xác suất hợp lệ khi API cung cấp đầy đủ hoặc ánh xạ về một vai sửa dự phòng đã quy định trước, ghi rõ số lần phải áp dụng.

## 4. Thử nghiệm tối thiểu

Dùng [Train-100](../validation/apibank_train100/README.md) cho hai cấu hình ghép cặp, gồm LiteMAS gốc và LiteMAS với quy tắc trên. Tổng cộng 200 lượt chạy nhiệm vụ. Không cần chạy lại Single, Fixed hoặc các decision model khác ở giai đoạn này. Khóa quy tắc và tiêu chí trước khi xem điểm. Không điều chỉnh riêng cho từng tên API hoặc ID.

- **Chỉ số phát triển.** Tỷ lệ bao phủ đủ các lời gọi nghiệp vụ tham chiếu, số lượt sinh trung bình, số quyết định, chi phí ghi nhận và số lần chạm trần 30. Báo riêng mức lặp, số lỗi không có quan sát và thao tác thành công bị lặp. Kiểm tra các cặp đổi kết quả bằng cách đọc yêu cầu và câu trả lời, tránh coi lời gọi thiếu fixture là lỗi chắc chắn.
- **Ngưỡng đề xuất để quyết định chạy tiếp.** Ưu tiên phiên bản bao phủ ít nhất bằng bản gốc và giảm từ 10% lượt sinh trung bình, hoặc tăng ít nhất 3/100 nhiệm vụ bao phủ với chi phí bình quân không tăng. Đây là ngưỡng kỹ thuật do người nghiên cứu chọn, chưa phải tiêu chuẩn ý nghĩa thống kê. Loại phương án làm tăng thao tác ghi sai hoặc lặp đã xác nhận. Nếu số lần can thiệp rất ít, ghi nhận chưa đủ dữ liệu để đánh giá.
- **Đánh giá chính thức.** Sau khi chốt phiên bản, giữ nguyên 242 nhiệm vụ, rubric ETP, vai trò, prompt nền, ngân sách và điều kiện dịch vụ. Báo ETP, cặp thắng / thua, McNemar hai phía và khoảng tin cậy ghép cặp cho chênh lệch ETP và lượt sinh. Đối chiếu chi phí kể cả quyết định và review. Nếu tái sử dụng 177/242 của LiteMAS cũ, công bố khác biệt thời điểm và nhà cung cấp. Không xem p lớn là bằng chứng tương đương.
- **Giới hạn.** Train-100 phát lại kết quả có sẵn và dùng tìm kiếm cục bộ. Thước đo bao phủ chỉ dùng sàng lọc ý tưởng. 242 nhiệm vụ đã được xem để hình thành giả thuyết, nên kết quả trên chúng là đánh giá lại trên tập cố định đã phân tích. Không mô tả như tập kiểm thử mù độc lập. Sau khi khóa chính sách, có thể áp dụng cùng quy tắc cho các decision model trong phần nghiên cứu tiếp theo.

Đây là đề xuất thiết kế và kế hoạch đánh giá. Chưa có kết quả thực nghiệm của phiên bản cải tiến.
