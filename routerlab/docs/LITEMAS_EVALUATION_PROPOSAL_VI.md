# Đề xuất chuẩn hóa đánh giá và chi phí cho LiteMAS v1

**Trạng thái đề xuất.** Dùng cho việc chốt manifest và thiết kế báo cáo trước inference. Giữ [giao thức v1](LITEMAS_RESEARCH_V1_VI.md), [lõi và adapter](LITEMAS_FRAMEWORK_V1_VI.md), [ma trận 51 ô](../reports/litemas_v1/README.md) và nhãn lịch sử. Các con số minh họa dưới đây dùng trace cũ, chưa quy đổi về một bảng giá chung.

## 1. Đối tượng so sánh

- Theo cách nhận quyết định của runner, Jev 1.14, Nemotron 3.5 Decision 8B và Gemini Decisions dùng lựa chọn có kiểu. DeepSeek Flash dùng chat sinh JSON. Ghi tên checkpoint, giao diện và provider riêng. Các mô hình có cùng giao diện có thể khác kiến trúc và quá trình huấn luyện. Không suy luận hiệu ứng nhân quả của giao diện từ so sánh khác checkpoint.
- Nếu cần đối chứng cho câu hỏi một SLM kiêm điều phối được đến đâu, thêm Qwen3.5-9B ở Routing Only trên API-Bank và ToolSandbox, dùng cùng checkpoint với expert, hai ngữ cảnh tách biệt. Trên τ² chỉ thêm Qwen3.5-2B sau khi xác minh lựa chọn hợp lệ. Đây là đối chứng theo backbone của từng môi trường, không xếp thành một model xuyên ba benchmark. Không đưa vào ma trận chính nếu mục tiêu chỉ là so sánh bốn cấu hình đã chọn.
- Trong từng workflow giữ nguyên state công khai, danh sách và thứ tự lựa chọn, expert, reviewer, trần thực thi, luật dừng, xử lý phản hồi lỗi và evaluator. Ghi cả lỗi parse, từ chối, cắt ngữ cảnh. Không retry đến khi model đưa ra lựa chọn hợp lệ. Giữa các hệ thống native, đối chiếu cùng task, worker, môi trường và evaluator, công bố khác biệt về controller, hành động và fit.
- Kiểm tra trước đợt chạy đủ ID, split, checkpoint thực trả, tier, mức song song, thời điểm, timeout và giới hạn lỗi. Đối chiếu lại sau chạy. Khóa 59 tệp chỉ bảo vệ nội dung trong danh mục. Chỉ so kết quả có cùng phạm vi đo. Không tái sử dụng một số liệu vì các số liệu khác trong cùng ô đã hợp lệ.

## 2. Chuỗi quyết định và điều kiện nhiệm vụ

Đơn vị phân tích chính là task. Tính tỷ lệ trên tập gộp lượt đủ điều kiện trong từng cấu hình, lưu cả tử và mẫu. Khi ước lượng độ bất định, lấy mẫu lại theo task hoặc cụm, không coi các bước cùng task là độc lập.

| Đại lượng | Quy ước |
|---|---|
| Quyết định điều phối / task | Số lần chọn hành động thật, kể cả STOP, chia số task. Đếm retry ở bảng chi phí. Đếm lựa chọn lỗi riêng. |
| Đổi expert | Số chuyển sang vai khác / số cặp phân công expert liên tiếp trong cùng chuỗi. Loại STOP, reviewer và sửa bắt buộc cùng tác giả. Lưu riêng lượt khởi tạo cố định. |
| Dùng nhiều expert | Số task có ít nhất hai vai trò expert thực thi / số task. Đếm vai trò, không đếm checkpoint hay reviewer. |
| Escalation | ESCALATE / (PASS + ESCALATE). Công bố số draft đủ điều kiện và số trường hợp không có quyết định hợp lệ. |
| Revision | REVISE / (ACCEPT + REVISE). Tách có gửi feedback, có sửa, có thay đổi bản nháp và có thực thi. |
| Phục hồi | Task đã có lỗi thực thi và cuối cùng thành công / task có lỗi thực thi. Không tính lỗi định dạng bản nháp như lỗi môi trường. |
| Lặp | Tách chữ ký bản nháp lặp và lệnh đã thực thi lặp. Công bố tỷ lệ task gặp mỗi hiện tượng. |
| Dừng | Tách STOP đề xuất, STOP được chấp nhận, hết ngân sách, timeout và kết thúc thật. Không so tỷ lệ STOP thô giữa các benchmark. |

Nếu không có cơ hội quan sát, báo N/A. Trên API-Bank chuỗi routing nằm trong một hành động, STOP chốt bản nháp và Finish mới trả lời. Trên ToolSandbox dùng chuỗi dispatch, ghi nhận STOP bị từ chối. Trên τ² chỉ screen batch có ghi và phân biệt sửa cùng tác giả với route mới. Luôn kèm số lần screen/task. Không suy ra reviewer tạo ra thành công chỉ từ tỷ lệ thành công của nhóm bị escalation.

Trước khi chạy, lưu một bảng gắn task với nhóm và phiên bản quy tắc. Dùng lookup/state/mixed trên API-Bank, factual_answer/state_change/insufficient_information trên ToolSandbox, Airline/Retail/Telecom trên τ². Các lớp phụ gồm level và thuộc tính multi-tool/multi-turn nếu có sẵn. Không dùng số bước đã chạy, lỗi hay kết quả để tạo độ khó trước chạy. Các nhóm đã xem trên kết quả cũ mang tính khám phá. Ghi n, cặp bất đồng và khoảng tin cậy. Dùng đúng 73 test chung khi có SkillOrchestra.

## 3. Một lần gọi, một bản ghi chi phí

Mỗi lần gửi request có một dòng kể cả retry, lỗi và timeout. Khóa nội bộ gồm run, benchmark, split, task, trial, logical_call_id và attempt_id. Lưu request_id nhà cung cấp khi có. Không trừ các lần gọi thật khác nhau chỉ vì cùng input.

| Nhóm trường | Dữ liệu tối thiểu |
|---|---|
| Định danh | method, mode, role, requested_model, resolved_model, provider, tier, timestamp |
| Tài nguyên | input_tokens, cached_input_tokens, cache_write_tokens, output_tokens, reasoning_tokens, GPU active seconds, tool units |
| Chi phí | reported_usd, billed_usd nếu đối soát được, normalized_usd, price_snapshot, source, missing_reason |
| Thời gian | begin, end, duration, status, retry, timeout, admission_wait |

Giữ nguyên usage gốc để phân biệt thiếu giá với giá 0. Không cộng reasoning khi đã nằm trong output. Không cộng token cache lần hai nếu đã nằm trong input. Đóng băng biểu giá theo model, nhà cung cấp, đơn vị, ngày và quy tắc cache. Tính giá chuẩn bằng tổng lượng sử dụng của từng hạng mục không trùng nhau nhân đơn giá tương ứng. Không áp cùng đơn giá cho các model khác nhau. Nếu muốn bỏ ảnh hưởng quota, cùng checkpoint free và paid dùng cùng đơn giá tham chiếu đã công bố. Khi không đủ thông tin, báo thiếu và tỷ lệ bao phủ thay vì gán 0.

## 4. Ba phạm vi chi phí

1. **Hệ thống giải task** gồm router, screening, reviewer, expert, orchestrator native, tool có phí trong triển khai và GPU do hệ thống trực tiếp thuê. Gọi API đã có phí thì không cộng thêm GPU của nhà cung cấp. Bao gồm retry trong episode. Gọi tổng này là C_agent.
2. **Chạy và chấm benchmark** gồm C_agent, caller hoặc user simulator, dịch vụ chỉ phục vụ mô phỏng và evaluator trả phí. Gọi là C_eval. Ghi riêng chi phí sandbox hoặc công cụ ngoài chưa đo được. Phân loại dịch vụ theo mục đích một lần trước chạy.
3. **Ngân sách cả đợt** gồm tổng C_eval trên lượt đã báo cáo, chi phí học/chọn handbook, pilot, lượt hạ tầng bị loại, GPU khởi động hoặc chờ, phí cố định và khoản chưa phân bổ. Mỗi khoản chỉ thuộc một mục. Không cộng chênh lệch số dư tài khoản vào phí trace khi chưa đối soát.

Xuất song song chi phí ghi nhận và chi phí theo giá chuẩn. Trong bảng so sánh chính dùng giá chuẩn khi đủ dữ liệu. Trong báo cáo ngân sách dùng chi tiêu thực và credit riêng. Với N task đã chấm và S thành công, báo tổng C_agent, tổng C_eval, C_agent/N, C_agent/S, C_eval/N và tỷ trọng (route + screen + reviewer + orchestrator)/C_agent. C_agent/S tính cả task thất bại trong tử số. Khi S = 0 báo N/A. Nếu chỉ có một phần chi phí, ghi rõ phần đã đo, không xếp hạng chi phí toàn phần. Khi so trên nhiều tập, không cộng trùng task hoặc lượt chạy giữa các tập giao nhau.

Với model chạy trên GPU chung, ưu tiên đo GPU theo từng cấu hình trong các khối chạy riêng có mức song song giống nhau. Nếu bắt buộc chia sẻ, phân bổ từng khoảng GPU theo tỷ trọng sử dụng đo được, tổng không vượt thời gian thiết bị. Không cộng thời gian wall-clock của các episode chạy song song để suy ra hóa đơn. Nếu không có dữ liệu phân bổ, báo tổng GPU theo đợt và tách riêng bảng API.

### Kiểm tra theo adapter

| Benchmark | Nguồn và cảnh báo |
|---|---|
| API-Bank | Đọc events theo kind. Hai quyết định next_action và screen có phí nằm ngoài trần 30 lượt sinh. Review thuộc trần đó. Backend ghi số attempts nhưng usage của phản hồi cuối không chứng minh phí của mọi lần thử. |
| ToolSandbox | Trong v1 dùng framework.usage của expert, reviewer, screen, route đúng một lần. Đối chiếu với public.usage. Phí user có thể chỉ ở trajectory[].executor.usage.user_simulator_cost_usd. Nếu có cả tổng user và chi tiết thì kiểm tra khớp rồi chọn một nguồn. Với native dùng usage_by_component và kiểm tra bằng tổng usage. |
| τ²-Bench | Đọc router, screen, review, caller, judge và worker GPU riêng. Không gán phí GPU bằng 0 chỉ vì worker.usd rỗng. Lượt repair_of có thể vẫn có screen. |

### Ví dụ kiểm tra trên 73 task ToolSandbox chung

USD theo trace Maps Data3. Phí model của hệ thống đã trừ user simulator. Chưa gồm công cụ ngoài, học handbook, retry thiếu usage và các phí khác ngoài trace. Chưa phải tổng chi phí triển khai.

| Cấu hình | Thành công | Model hệ thống | Simulator | Tổng model | Model hệ thống / thành công |
|---|---:|---:|---:|---:|---:|
| Single | 47 | 0,129837 | 0,001227 | 0,131064 | 0,002763 |
| Jev 1.14 Routing Only | 48 | 0,136665 | 0,003786 | 0,140451 | 0,002847 |
| Nemotron Routing Only | 50 | 0,120178 | 0,003853 | 0,124030 | 0,002404 |
| Gemini Decisions Routing Only | 48 | 0,154353 | 0,002869 | 0,157222 | 0,003216 |
| Magentic-One | 47 | 3,283600 | 0,017847 | 3,301447 | 0,069864 |
| SkillOrchestra | 48 | 1,190794 | 0,006479 | 1,197272 | 0,024808 |

### Độ trễ

Đo bằng đồng hồ monotonic từ lúc bắt đầu xử lý task đến khi môi trường nhận kết quả kết thúc hoặc áp giới hạn. Tính cả tool, simulator, review, retry và backoff trong episode. Tách chờ được xếp lịch trước khi chạy, khởi động và chấm hậu nghiệm. Không cộng thời gian các lời gọi song song để thay thế thời gian đầu cuối. Báo P50, P95 trên mọi episode đã chấm, tỷ lệ timeout, số mẫu có thời gian hợp lệ, provider, tier và mức song song. Khi thiếu mốc thời gian tương thích, giữ điểm và đánh dấu latency lịch sử là N/A.
