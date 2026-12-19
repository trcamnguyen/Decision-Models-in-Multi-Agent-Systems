# LiteMAS và LiteMAS + Progress · Thiết kế chung v1

Tài liệu chuẩn cho lần chạy mới trên ba benchmark. Các tài liệu pilot và module lịch sử vẫn mô tả đúng giao thức cũ. [Câu hỏi nghiên cứu](LITEMAS_RESEARCH_V1_VI.md) · [Triển khai](LITEMAS_IMPLEMENTATION_V1_VI.md) · [Mã nguồn](../src/routerlab/litemas/).

## Hợp đồng chung

Mỗi episode có một mode bất biến. Router chọn expert hoặc STOP trong tập hành động gốc. Expert tạo bản nháp riêng. Tại checkpoint của adapter, decision model chọn PASS hoặc ESCALATE. PASS giải phóng bản nháp cho workflow. ESCALATE gọi reviewer độc lập. ACCEPT giải phóng bản nháp, REVISE gửi nhận xét riêng cho chính tác giả, tối đa hai lần sửa liên tiếp. Bản sửa được sàng lọc lại nếu thuộc checkpoint. Không gửi bản REVISE tới môi trường. STOP, review và hành động kết thúc có ý nghĩa riêng theo từng môi trường. Kết quả thực thi do adapter gốc ghi nhận. Không dùng evaluator làm phần thưởng trực tuyến.

Trong nhánh Progress chỉ thêm khóa `progress` ở **đầu vào decision model**. Không thay thông điệp cho expert, reviewer hoặc simulator, không đổi options, budget hay cách thực thi. Giữ nguyên lịch sử công khai và thông tin có sẵn ở cả hai bên. Tác động đo được là phần bổ sung của biểu diễn này. Không loại bỏ các tín hiệu trùng đã có sẵn trong trạng thái gốc. Mỗi lần gọi quyết định ghi checkpoint, lựa chọn và đặc trưng thực sự gửi. Bản nháp, feedback và log quyết định là dữ liệu nội bộ.

### Mười trường cố định

| Trường | Định nghĩa tại thời điểm quyết định |
|---|---|
| current_expert | Tác giả phương án mới nhất trong chuỗi đang xét |
| consecutive_same_drafts | Độ dài đuôi các bản nháp có cùng chữ ký, tính cả bản hiện tại |
| consecutive_same_expert | Độ dài đuôi cùng tác giả trong chuỗi |
| argument_change_count | Số khóa thêm, xóa hoặc đổi giá trị so với bản trước nếu cùng công cụ đơn |
| schema_valid | Kiểm tra cấu trúc và tham số theo schema hiển thị, không xác nhận ý định |
| error_type | format, unavailable_tool, unexpected_argument, missing_argument, invalid_type, invalid_finish hoặc null |
| previous_execution_failed | Đã quan sát lỗi của cùng tên và đối số chuẩn hóa trong episode |
| remaining_task_budget | Lượt còn lại theo đơn vị của adapter tại thời điểm quyết định |
| previous_review_count | Số lượt reviewer đã gọi trong episode |
| revision_count | Số REVISE đã nhận trong chuỗi sửa hiện tại |

Dữ liệu không có được biểu diễn bằng null. Có lịch sử rỗng thì số đếm là 0. Chữ ký bỏ qua thứ tự khóa và ID vận chuyển, giữ nội dung chuỗi, thứ tự danh sách và thứ tự công cụ trong batch. So số theo kiểu khai báo. Chỉ so hành động với bản ghi lỗi xác định được tên và tham số. Trạng thái từng lỗi không bắt buộc dừng hay chặn thử lại. Bản nháp mới được tính trước khi gửi quyết định, không dùng kết quả tương lai.

## Thích nghi

| | API-Bank | ToolSandbox | τ²-Bench |
|---|---|---|---|
| Expert pool | proposer, binder, verifier | 6 vai trò theo capability của ToolSandbox | 3 executor theo dịch vụ, không đưa domain thật cho router |
| Routing | Bắt đầu bằng proposer, chọn tiếp trong một hành động | Trước mỗi dispatch, giữ logic giao artifact và hỏi người dùng | Trên lịch sử native được phép xem, trước lượt expert thường |
| Screening | Mỗi bản nháp kể cả Finish | Mỗi batch tool call và phản hồi artifact của worker trước khi chuyển cho dispatcher | Chỉ đề xuất có write theo danh mục native, trước khi commit |
| Chuỗi so sánh | Bản nháp của một hành động môi trường | Các lần sửa cùng một phản hồi worker | Các đề xuất ghi trong cùng chuỗi sửa |
| Đơn vị ngân sách | 30 lượt sinh gồm reviewer, tối đa 6 mỗi hành động và 10 hành động | Dispatch còn lại theo config, giới hạn tool và deadline riêng. Review và sửa tính chi phí riêng | Native steps còn lại gồm lượt riêng theo orchestrator |
| Khi hết lượt sửa | Giữ quy tắc bản được duyệt gần nhất của etp30 | Ngừng episode nếu bản bị bác không thể sửa tiếp, không phát lại bản bị bác | Rút proposal theo Core và quay lại điều phối |
| Đầu ra | Finish gửi câu trả lời, STOP chọn bản nháp | STOP dùng finalizer của ToolSandbox | STOP theo giao thức native |

ToolSandbox và τ² định tuyến ở biên giữa các lượt. Khi đã có phản hồi được sàng lọc, dùng chuỗi gần nhất cho đến lúc có phản hồi mới. Khi không có chuỗi tương ứng, không bịa bản nháp. Lệnh đọc chưa qua screening của τ² không phải bản nháp ghi. Không so trực tiếp số bước giữa những đơn vị khác nhau.

## Ranh giới phiên bản

Đây là bản thích nghi theo nguyên tắc của [Jev-LiteMAS](https://arxiv.org/abs/2610.21411). Không tuyên bố tái tạo toàn bộ hệ thống của tác giả. Sử dụng cùng quyết định hữu hạn và cách chiếu trạng thái, giữ checkpoint và ràng buộc từng simulator. Không gộp trace cũ vào v1 chỉ vì trùng tên phương pháp. Mọi phép so sánh phải có cùng phiên bản, tập nhiệm vụ và điều kiện đã khai báo.

## Điểm vào của từng benchmark

Đọc [đặc tả v1](../configs/litemas/v1.json) và kiểm tra [khóa](../configs/litemas/v1.lock.json) qua `routerlab.litemas.frozen.prepare(benchmark, mode)`. Hàm này kiểm tra mã nguồn trước khi nạp adapter trong môi trường Python tương ứng. Chọn mode một lần cho mỗi cấu hình, tạo client và episode riêng cho từng task. Không sử dụng runner lịch sử để gắn nhãn v1.

| Benchmark | Hàm do prepare trả về | Điều kiện riêng |
|---|---|---|
| apibank | `run(initial, level, client)` | Dùng `litemas.apibank.Client(meter, router)` hoặc client theo EpisodeBackend. Giữ môi trường 242 đã duyệt và cơ chế online của runner tương ứng. Lưu events từ client cùng kết quả. |
| toolsandbox | `run(spec, scenarios, config, clients, reviewer=reviewer, router_client=router_client)` | Tạo config bằng `litemas.toolsandbox.official_config(router_model, kind=...)`. Dùng decision_model cho adapter hữu hạn hoặc model cho chat. Đưa reviewer riêng vào hai nhánh có screening. Ghi cả public và private như pilot. |
| tau2 | `run(obj, bundle, router=router)` | Gắn một lần vào orchestrator Global Dual với dispatch đã khởi tạo. Dùng `prerequisite`, 150 bước, 10 lỗi, 900 giây. Lưu `obj.litemas.trace()` cùng routes và log native. |

API-Bank và τ² hỗ trợ chat trả lựa chọn hữu hạn qua [ChatChoice](../src/routerlab/litemas/choices.py). Với API-Bank dùng `Client(meter, chat_client, factory=chat_factory(deadline))`. Với τ² truyền `adapters` có khóa next_action và screen cùng client và các contract ROUTE, SCREEN gốc. Deadline là mốc monotonic tuyệt đối. Không dùng hai checkpoint khác nhau cho cùng cặp quyết định.

### Điều kiện cố định trong mỗi khối

- **API-Bank.** Giữ expert Qwen3.5-9B, reviewer DeepSeek V4.1 Flash 1214, toàn bộ 242 task. Parser nội bộ chỉ dùng tên, đối số, kiểu và danh sách tool đang hiển thị. Không dùng mẫu validation làm test. `previous_execution_failed` là null cho Finish và nội dung không phân tích được. Với công cụ có tên, false nghĩa là chưa quan sát thấy lần lỗi trùng đủ tên và đối số.
- **ToolSandbox.** Giữ current_state_v3, operation_handoff, operation_grounding, direct_clarification và tín hiệu gốc routing_streaks cho cả ba nhánh. 12 dispatch, 16 tool call, tối đa 7 tool call mỗi dispatch, 600 giây. Worker và user simulator dùng Qwen3.5-9B theo cấu hình cap-7. Reviewer riêng dùng DeepSeek V4.1 Flash 1214. Sàng lọc batch và artifact, không sàng lọc user simulator. Với artifact dạng văn bản, schema_valid và previous_execution_failed là null. Dispatcher vẫn chịu trách nhiệm parse artifact và xử lý STOP theo môi trường. Đọc usage theo nhóm trong framework, không cộng lần nữa vào usage tổng.
- **τ²-Bench.** Giữ [Global Dual](TAU2_DECISION_MODELS_VI.md), executor Qwen3.5-2B và reviewer DeepSeek V4.1 Flash 1214 theo cấu hình Together. Chỉ ghép lỗi với tool call công khai theo ID. Không đưa domain ẩn hoặc policy miền khác vào screening. Một batch nhiều lệnh lấy dấu hiệu thất bại nếu có ít nhất một lệnh trùng lỗi, không tính chênh lệch tham số đơn.

Mức kiểm tra schema là kiểm tra sơ bộ top-level theo định dạng từng benchmark, không phải bộ xác minh toàn bộ JSON Schema. Bộ đếm lượt sinh của API-Bank, dispatch của ToolSandbox và native step của τ² có đơn vị khác nhau. Khi so model, giữ riêng từng benchmark. Checkpoint, dữ liệu bên ngoài và chi phí thực tế cần đối chiếu thêm ở manifest đợt chạy.
