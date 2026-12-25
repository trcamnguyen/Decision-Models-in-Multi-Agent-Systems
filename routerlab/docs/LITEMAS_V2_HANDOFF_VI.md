# LiteMAS v2 · Bàn giao triển khai và thực nghiệm khóa luận

**Phạm vi chính thức hiện tại gồm API-Bank và ToolSandbox.** Phương pháp đề xuất là **Jev-LiteMAS + Progress + Structured Regeneration (SR)**. Mục tiêu chính là so sánh các mô hình ra quyết định đã huấn luyện sẵn trong điều phối hệ đa tác tử dùng SLM. Benchmark thứ ba sẽ chọn giữa τ²-Bench và BFCL sau. Chưa đưa benchmark thứ ba vào ma trận, dự toán hay điều kiện khởi chạy đợt này.

**Trạng thái** — Đã chốt thiết kế nghiên cứu. Chưa khóa mã v2 và chưa duyệt ngân sách cho đợt chạy chính. Tài liệu này cập nhật các lựa chọn trong [giao thức v1](LITEMAS_RESEARCH_V1_VI.md), [ma trận v1](../reports/litemas_v1/README.md) và [đề xuất đo chi phí](LITEMAS_EVALUATION_PROPOSAL_VI.md). Giữ nguyên khóa v1 và các kết quả lịch sử.

## 1. Lời nhắn cho chat chính

> Đọc `routerlab/docs/LITEMAS_V2_HANDOFF_VI.md`. Bắt đầu từ bước 1 ở mục 8. Kiểm tra workspace và các commit trước khi tích hợp. Giữ prompt gốc, giới hạn hiện tại và dữ liệu v1. Thực hiện các bước cài đặt, kiểm thử, phát lại ngoại tuyến và lập ma trận còn thiếu. Trước khi dùng dịch vụ tính phí, báo bảng dự toán và phần cần duyệt. Không dùng lại hạn mức các đợt trước.

### Ba quyết định ưu tiên khi có xung đột

1. **Giữ prompt gốc của từng benchmark và từng giao thức.** Trên API-Bank Strict, giữ mẫu `[ApiName(key='value', ...)]`. Không bật `--example`, không chèn ví dụ FindBook, không dùng B6/B7 trong bảng chính. Giữ hướng dẫn JSON riêng cho đúng lượt sửa SR sau REVISE. Giữ nguyên prompt ETP và ToolSandbox. Không sửa ngầm đầu ra cho bất kỳ nhánh nào.
2. **Giữ giới hạn đang áp dụng** theo mục 4. Không tăng bước, tự thêm trần sinh cho ToolSandbox hoặc kéo dài timeout để bù thời gian bị loại khỏi thống kê.
3. **Báo kết quả tổng cuối theo cấu hình** gồm chất lượng, USD chuẩn hóa, thời gian hoàn thành đã loại lỗi hạ tầng và retry, tổng token sử dụng. Không tách chi phí từng vai trò trong bảng chính. Nhật ký chi tiết và chi tiêu thực vẫn phải lưu để đối soát.

## 2. Đầu vào đã có và phần cần tích hợp

- Mã SR trên [repo teammate, commit 158179b](https://github.com/trcamnguyen/Decision-Models-in-Multi-Agent-Systems/commit/158179b74d00037dcf0b765426b020ff66ea508a) thuộc nhánh `codex/apibank-dynamic-routing`. [Tài liệu sử dụng](https://github.com/trcamnguyen/Decision-Models-in-Multi-Agent-Systems/blob/158179b74d00037dcf0b765426b020ff66ea508a/routerlab/docs/APIBANK_PROGRESS_SR_VI.md) và [runner](https://github.com/trcamnguyen/Decision-Models-in-Multi-Agent-Systems/blob/158179b74d00037dcf0b765426b020ff66ea508a/routerlab/scripts/run_apibank_progress_sr.py) ở chính commit này.
- Khi soạn bàn giao, checkout ChatDev đang ở `codex/mbpp-dynamic-routing`, có thay đổi cục bộ và khác remote của teammate. Chưa thấy hai mô-đun `action_edit.py` và `structured_regeneration.py` của bản đóng gói trong `src/routerlab/apibank/` tại đây. So sánh trước khi tích hợp bốn tệp gồm hai mô-đun trên, runner và `tests/test_apibank_structured_regeneration.py`. Không chuyển nhánh hay ghi đè worktree đang làm dở. Không phụ thuộc đường dẫn thư mục paper trên máy cá nhân.
- Bản API-Bank đã công bố hỗ trợ Jev và Nemotron cho Core, Progress, Instruction, SR. Mở rộng cho Gemini Decisions và DeepSeek. Kết nối Routing Only qua adapter cùng hợp đồng quyết định. Kiểm tra URL và checkpoint thực trả, không tự đổi model khi nhà cung cấp lỗi.
- [Lõi v1](../src/routerlab/litemas/core.py) có Routing Only, Core và Progress. [Adapter ToolSandbox](../src/routerlab/litemas/toolsandbox.py) hiện gửi feedback văn bản sau REVISE. Cần cài SR cho proposal của worker, giữ cơ chế dispatch và evaluator. Tách mô-đun, cấu hình, test và danh mục băm v2 để vẫn kiểm tra được [khóa 59 tệp v1](../configs/litemas/v1.lock.json).

## 3. Câu hỏi nghiên cứu và ma trận

| Câu hỏi | So sánh định trước | Kết luận được phép |
|---|---|---|
| RQ1 — Điều phối động giúp gì so với các baseline? | So sánh hệ thống trên cùng task. Dùng Jev 1.14 làm mốc cố định cho các đối chiếu với baseline, báo đầy đủ các router | Tác động tổng thể của từng cấu hình. Công khai khác biệt ngân sách và orchestrator |
| RQ2 — Thay decision model ảnh hưởng thế nào? **Câu hỏi chính** | So từng cặp router trong cùng một hàng workflow. Giữ expert, reviewer, prompt, tool, giới hạn, scorer và task | Chất lượng, chi phí, độ trễ, hành vi và nhóm nhiệm vụ phù hợp. Không quy khác biệt giữa các checkpoint cho riêng loại giao diện |
| RQ3 — Progress và SR đóng góp gì? | Core → Progress → Progress + SR trên cùng Jev hoặc Nemotron. Core → Proposed trên cả bốn router | Tách hai bước trên Jev và Nemotron. Core → Proposed chỉ đo cải tiến gộp. SR ở đây gồm chỉ dẫn sửa và định dạng có cấu trúc |

### Ma trận mỗi benchmark cho thực thi tự chủ

| Phương pháp | Jev 1.14 | Nemotron | Gemini Decisions | DeepSeek | Số cấu hình |
|---|---|---|---|---|---:|
| Single, Fixed, Random, Magentic-One, SkillOrchestra | Mỗi baseline dùng chính sách riêng | — | — | — | 5 |
| M1 Routing Only | Có | Có | Có | Có | 4 |
| M2 LiteMAS Core | Có | Có | Có | Có | 4 |
| M3 LiteMAS + Progress | Có | Có | — | — | 2 |
| M4 LiteMAS + Progress + SR | Có | Có | Có | Có | 4 |
| **Tổng** | | | | | **19** |

| Giao thức | Tập và đơn vị | Quy mô một lượt trước khi trừ kết quả kế thừa |
|---|---|---:|
| API-Bank ETP | [242 nhiệm vụ](../manifests/apibank_etp_s42_242.json) gồm 161 L1, 41 L2, 40 L3 | 19 × 242 = 4.598 episode |
| ToolSandbox | 73 test chung từ [129 scenario](../manifests/toolsandbox_inventory_s42.json). Chấm native và ETP trên cùng trace | 19 × 73 = 1.387 episode |
| API-Bank Strict | [150 hội thoại](../manifests/apibank_jev_s42.json), 447 dự đoán gồm 158 L1, 44 L2, 245 L3 | M2 và M4 × 4 router × 447 = 3.576 điểm |

Tổng hai tập tự chủ là **5.985 episode**. Strict là một giao thức dự đoán riêng, không cộng vào số episode. Bảng Strict tám cấu hình trả lời RQ2 và tác động gộp ở RQ3. Không suy ra kết quả Strict của năm baseline từ ETP. Không gộp điểm hai benchmark thành một trung bình.

Dùng seed chia tập 42. Chạy một lượt đầy đủ. Nếu ngân sách cho phép, ưu tiên Random với ba seed định trước rồi lặp cấu hình chính. Hai seed bổ sung cho Random cần thêm 630 episode. Random chọn đều trong tập hành động hợp lệ tại mỗi quyết định, theo cùng quy tắc cho phép STOP của M1. Ghi seed và chính sách cố định trước chạy.

## 4. Hợp đồng phương pháp và giới hạn

| Thành phần | Quy định |
|---|---|
| Decision model | `typesafe/jev-1.14`, `nvidia/nemotron-3.5-decision-8b`, `google/gemini-decision-1-20261111`, `deepseek/deepseek-v4.1-flash-1214`. Đây là ID dự kiến theo cấu hình cục bộ, cần xác minh khả dụng trước chạy |
| Giao diện | Ba model đầu trả lựa chọn có kiểu. DeepSeek sinh JSON giới hạn lựa chọn. ROUTE và SCREEN cùng checkpoint trong một cấu hình, cùng thông tin và hành động hợp lệ. Dùng ngữ cảnh tách biệt cho router và reviewer |
| Sinh nội dung | Expert `qwen/qwen3.5-9b`, reviewer `deepseek/deepseek-v4.1-flash-1214`, simulator ToolSandbox `qwen/qwen3.5-9b`. Nhiệt độ 0 khi hỗ trợ. Khóa provider, tier, reasoning, token cap theo từng vai trò và benchmark |
| M1 | Chỉ chọn expert hoặc STOP, không SCREEN hay reviewer |
| M2 | SCREEN chọn PASS hoặc ESCALATE. Reviewer chọn ACCEPT hoặc REVISE. PASS và ACCEPT giải phóng đề xuất cho workflow. REVISE trả về đúng expert, tối đa hai lần sửa |
| M3 | M2 cộng 10 trường [Progress v1](../configs/litemas/v1.json) cho ROUTE và SCREEN. Không thêm thông tin này vào prompt expert hoặc reviewer |
| M4 | M3 cộng SR sau REVISE. Không kích hoạt SR trực tiếp từ lỗi công cụ, không masking, không ép STOP, không tự đổi expert, không cho phép nhãn hay đáp án tham chiếu đi vào controller |

| Quy định | API-Bank | ToolSandbox |
|---|---|---|
| Expert pool | Proposer, Binder, Verifier | Sáu vai trò trong [contracts.py](../src/routerlab/toolsandbox/contracts.py), giữ tool được cấp theo vai trò |
| Đơn vị screening | Một bản nháp lời gọi hoặc Finish trong ETP. Strict không có Finish | Đề xuất trước dispatch, có thể gồm nhiều tool call hoặc phản hồi |
| Ngân sách | Strict tối đa 6 lượt sinh mỗi điểm. ETP động 10 hành động, 6 lượt sinh mỗi hành động, 30 lượt sinh toàn task gồm reviewer và sửa. ROUTE/SCREEN tính phí riêng. Single 30 hành động. Fixed 10 hành động, tối đa 20 lượt sinh | [Cap 7](../configs/toolsandbox/official_single_cap7.yaml) gồm 12 dispatch, 16 tool call toàn scenario, tối đa 7 mỗi dispatch, 600 giây. Giữ cách đếm hiện tại. Không chuyển trần 30 của API-Bank sang ToolSandbox |
| Hành động sau REVISE | JSON gồm `action_id` và `arguments`. Ánh xạ theo thứ tự công cụ hiển thị. Chỉ ETP có Finish | Cần cài hai nhánh JSON phân biệt batch có thứ tự và phản hồi văn bản. Chuyển về đúng proposal native, giữ quy tắc hỏi làm rõ, quyền tool và ngân sách còn lại |
| Đầu ra lỗi | Giữ đầu ra thô cho SCREEN, không đoán giá trị | Không thực thi một phần batch sai, không tự thêm tool hay đối số. Trả về đường kiểm tra lỗi của workflow và ghi lý do. Test bảo đảm không rò rỉ JSON nội bộ tới user |

Ví dụ hợp đồng SR ToolSandbox cần kiểm thử trước khi khóa v2. ID là chỉ số của công cụ nhìn thấy ở lần sửa này. Không dùng ID toàn cục hoặc ánh xạ theo tên scenario.

```json
{"type":"tool_calls","actions":[{"action_id":2,"arguments":{"enabled":true}}]}
```

```json
{"type":"response","content":"Which contact should I use?"}
```

Mỗi lần sửa đều phải qua SCREEN lại. Giữ thứ tự, kiểu dữ liệu và giá trị do expert sinh. Không dùng ví dụ trên để sửa prompt thường. Một lần REVISE hợp lệ tiêu tốn tài nguyên của phương pháp.

## 5. Đo tài nguyên từ đầu đến cuối mỗi task

**Một đơn vị đo** là một episode ETP, một scenario ToolSandbox hoặc một điểm dự đoán Strict. Dùng cùng đơn vị cho chất lượng, USD, giây và token trong cùng một bảng. Đo cả những task kết thúc với kết quả sai, chạm giới hạn hoặc STOP sớm. Báo số mẫu có dữ liệu đầy đủ. Không thay thiếu dữ liệu bằng 0.

### Thời gian hữu ích

Dùng đồng hồ monotonic. Bắt đầu khi worker nhận và bắt đầu xử lý task trong môi trường đã khởi động. Kết thúc khi môi trường nhận kết quả cuối hoặc workflow dừng theo luật. Strict dừng khi nộp lời gọi, trước khi chấm. Không tính xếp hàng trước khi bắt đầu, khởi động dùng chung, huấn luyện handbook, chấm hậu nghiệm và viết báo cáo.

```text
T_raw(i) = end(i) − start(i)
T(i) = T_raw(i) − thời lượng hợp các khoảng trễ hạ tầng cần loại trong task i
```

- Loại thời gian yêu cầu hạ tầng thất bại, kết nối lỗi, gặp giới hạn tốc độ, chờ backoff, chờ gửi lại và phần thực thi thừa do khởi chạy lại. Với một logical call, chỉ giữ thời gian của lượt trả kết quả dùng được, kể cả khi đó là lần gửi lại thành công. Nếu chạy lại toàn episode sau lỗi hạ tầng, giữ đúng episode hợp lệ cuối cùng. Không trừ thời gian của lượt hỏng một lần nữa nếu đồng hồ đã bắt đầu lại.
- Giữ thời gian của ROUTE, SCREEN, review, sửa SR, tool, tương tác simulator và mọi hành động nghiệp vụ thực sự diễn ra. Sai schema, gọi sai tool, REVISE, lặp quyết định, dừng vì hết budget là hành vi của phương pháp. Không đánh dấu chúng là lỗi hạ tầng để loại thời gian.
- Cắt các khoảng loại theo biên task, hợp nhất phần chồng lấn và chỉ trừ phần chặn tiến trình. Nếu nhánh khác vẫn làm việc hữu ích song song, không trừ thời gian hữu ích đó. Không cộng thời gian của các request song song. Deadline gốc vẫn chạy trên thời gian thực.
- Nếu chỉ có tổng thô và số lần retry, thiếu mốc để trừ chính xác, ghi N/A cho thời gian chuẩn hóa. Không ước lượng từ trung bình batch hoặc chia wall time của cả batch cho số task.

### USD chuẩn hóa và token

Dùng **tổng tài nguyên hệ thống giải task** theo công thức đã thống nhất. Tính mọi yêu cầu cần thiết từ khi bắt đầu đến khi kết thúc, kể cả khi task không đạt. Với baseline native, tính cả orchestrator. Đếm mỗi request đúng một lần.

```text
K(i) = Σ (input_tokens + output_tokens) của các lời gọi hệ thống trong task i
C(i) = Σ [Σ (tokens ở nhóm giá j × giá USD/triệu token của nhóm j) / 1.000.000]
       + phí công cụ trực tiếp có tính tiền cho hệ thống
```

- Tổng gồm expert, router, screening, reviewer, sửa, orchestrator và các bước sinh phục vụ task. Không cộng thêm một dòng SR nếu đã tính lần sinh của expert. Với giá cache riêng, chia input thành nhóm không trùng nhau. Không cộng token cache hoặc reasoning hai lần nếu đã nằm trong input hoặc output.
- Cố định bảng giá theo checkpoint, nhà cung cấp, tier và ngày trước chạy. Cùng checkpoint miễn phí và trả phí quy về cùng giá tham chiếu đã chọn. Không dùng giá của model này để quy đổi model khác. Giữ usage thô và hóa đơn thực riêng để đối soát giới hạn tiền.
- Áp dụng cùng phạm vi lượt hợp lệ cho USD chuẩn hóa và token. Loại chi phí hạ tầng thừa do các lượt gửi lỗi, lưu riêng mọi khoản thực thu kể cả retry. Nếu lượt gọi trả về quyết định sai hoặc JSON không hợp lệ thì vẫn tính. Không loại toàn bộ chi phí của task thất bại.
- Theo phạm vi hệ thống đã chọn trong [đề xuất đo chi phí](LITEMAS_EVALUATION_PROPOSAL_VI.md), phí và token của user simulator, evaluator, pilot, học handbook và dịch vụ chỉ phục vụ mô phỏng nằm trong sổ ngân sách riêng. Thời gian tương tác simulator vẫn nằm trong T vì workflow phải chờ phản hồi. Không cộng cả tổng usage và các phần con.
- Khi không có đủ dữ liệu giá, usage hoặc định danh, ghi rõ ô thiếu và độ phủ. Kiểm tra riêng trường hợp decision endpoint không trả output token. Chỉ gán 0 khi có bằng chứng.

**Ví dụ nghiệm thu.** Một task kéo dài 20 giây, trong đó có 2 giây request lỗi và 3 giây chờ retry, hai khoảng không chồng nhau. Lượt gọi lại thành công mất 4 giây và SR mất 2 giây, đều đã nằm trong 20 giây. Kết quả phải là **15 giây**. Giả sử các request hợp lệ dùng tổng cộng 10.000 input và 1.000 output, đơn giá minh họa 0,05 và 0,20 USD/triệu, không cache hay tool tính phí. Tổng là **11.000 token** và **0,0007 USD**. Nếu hai khoảng cần loại dài 2 và 3 giây chồng nhau 1 giây, kết quả phải là **16 giây**.

### Bảng chính chỉ trình bày số tổng hợp cuối

Một dòng mỗi cấu hình. Giữ tổng nội bộ `sum_usd`, `sum_seconds`, `sum_tokens`. Trong bảng so sánh, chia từng tổng cho N đơn vị đã chấm để được chi phí hoàn thành trung bình một đơn vị, gồm cả kết quả trượt. Nếu có nhiều seed, lấy trung bình từng task trước khi gộp. Không cộng giây giữa các task để suy ra thời gian chạy lô.

| Giao thức | Phương pháp | Router | N | Chất lượng | USD chuẩn hóa/đơn vị ↓ | Giây hữu ích/đơn vị ↓ | Tổng token/đơn vị ↓ |
|---|---|---|---:|---|---:|---:|---:|
| API-Bank Strict | M4 | Jev | 447 | Strict ACC | — | — | — |
| API-Bank ETP | M4 | Jev | 242 | ETP | — | — | — |
| ToolSandbox test | M4 | Jev | 73 | Similarity và ETP | — | — | — |

Trong tệp phân tích có thể tính thêm P50, P95 và USD/thành công bằng tổng C chia số task đạt, ghi N/A khi không có task đạt. Không thêm cột chi phí từng vai trò, retry hoặc giá thô vào bảng chính. Không gán chi phí của ETP cho Strict hoặc ngược lại.

### Thay đổi kỹ thuật cần làm trước pilot

- [API-Bank backend](../src/routerlab/apibank/backend.py) đo quanh vòng thử lại. [Transport Nemotron](../scripts/run_apibank_nemotron.py) còn có vòng retry riêng. Gắn mốc ở tầng gửi HTTP thực, tránh trừ lại ở tầng ngoài.
- [ToolSandbox workflow](../src/routerlab/toolsandbox/workflow.py) cộng `solve_seconds` và usage các attempt trong `run_episode_with_retry`. Lưu từng attempt trước bước gộp, giữ dữ liệu gốc để đối soát. Kiểm tra cả retry bên trong client, kể cả khi retry toàn episode bằng 0.
- Lưu tối thiểu run, cấu hình, benchmark, split, task, seed, logical call ID, attempt ID, request ID, role, model yêu cầu và thực trả, provider, tier, thời điểm bắt đầu/kết thúc, loại lỗi, mốc chờ, lượt được dùng, token và nguồn giá. Tách log riêng tư khỏi trạng thái model. Chỉ đưa thống kê tổng hợp ra báo cáo.
- Test tối thiểu gồm thành công ngay, timeout rồi thành công, hai khoảng lỗi chồng nhau, task chạy lại, lỗi nghiệp vụ rồi SR thành công, hết budget, thiếu usage, cache, giá free, simulator và request trùng ID. Kiểm tra T nằm trong khoảng từ 0 đến T_raw.

## 6. Chấm điểm, kiểm định và chống thiên lệch

- **API-Bank Strict** dùng tên API và checker bản địa trên lịch sử tham chiếu. Giữ cả 59 điểm mà lần phát lại tham chiếu trước bị từ chối. Ghi rõ đây là tập 447 điểm, khác 445 điểm trong nghiên cứu Jev-LiteMAS. Không tự loại điểm sau khi xem kết quả.
- **API-Bank ETP** dùng [rubric ETP](APIBANK_ETP_V1_VI.md) và manifest 242. Chấm mục tiêu, bằng chứng thực thi, hậu quả và phản hồi cuối sau khi khóa trace. Coverage và Finish trên Train-100 chỉ phục vụ phát triển.
- **ToolSandbox** dùng native similarity và [ETP](TOOL_SANDBOX_END_TASK_PASS_RUBRIC_V1_VI.md) trên cùng quỹ đạo. Lưu milestone, minefield và lỗi để phân tích. Giữ [protocol cap 7](TOOL_SANDBOX_OFFICIAL_PROTOCOL_VI.md), phiên bản môi trường, Maps Data3 và cấu hình simulator nhất quán. Khóa hash ba tập `runs/toolsandbox/native-systems/paired-s42/manifests/{train,validation,test}.json`. Kiểm tra không trùng ID, hợp đủ 129. Không dùng 73 test để chọn handbook.
- Đóng băng rubric, danh sách loại mẫu và cách xử lý bất đồng trước đợt mới. Che model, phương pháp, điểm cũ và thứ tự gốc. Chấm độc lập các ca bất đồng quan trọng và mẫu ngẫu nhiên phân tầng, ghi tỷ lệ đồng thuận và Cohen’s kappa khi có hai người chấm. Báo riêng phần lấy mẫu có chủ đích. Tập 242 và Strict-447 đã được xem trong phát triển. Không gọi chúng là test mù.
- Ghép đúng ID và nguồn. Dùng McNemar chính xác hai phía cho cặp nhị phân độc lập, hoán vị theo hội thoại cho Strict, bootstrap ghép cặp theo task hoặc cụm cho similarity, chi phí, thời gian và token. Báo chênh lệch, khoảng tin cậy 95%, thắng/thua/hòa khi phù hợp. Hiệu chỉnh Holm theo từng họ RQ trong từng benchmark, không tính nhiều seed như task độc lập.
- Phân tích hành vi riêng theo nhóm đã có trước chạy. API-Bank chia lookup, state, mixed và level. ToolSandbox chia factual answer, state change và insufficient information. Đo đổi expert trên các chuyển tiếp hợp lệ, ESCALATE trên SCREEN, REVISE trên review, phục hồi trên task có lỗi thực thi, hành động lặp trên các cặp hành động thực thi liên tiếp. Không dùng số bước đã chạy để xác định độ khó ban đầu.

## 7. Kế thừa kết quả và baseline

| Nguồn | Việc cần kiểm tra |
|---|---|
| [Ma trận lịch sử](../reports/litemas_v1/matrix.csv) | Đối chiếu từng ô và từng metric với manifest v2. Chỉ kế thừa điểm khi đúng tập, checkpoint, prompt, tool, ngân sách, điều kiện và scorer. Thiếu mốc retry không được suy ra thời gian chuẩn hóa |
| API-Bank | A2 = Jev Core, A5 = Jev Proposed, B3 = Nemotron Progress, B5 = Nemotron Proposed là ứng viên kế thừa. A1 đổi backbone, B4 là Instruction Only, B6/B7 dùng prompt khác. Để riêng các dòng này. So sánh Single 30 cũ với [Single matched](../reports/apibank_skillorchestra/README.md) trước khi chọn chính sách dùng chung |
| ToolSandbox | Kiểm tra lại [Single, routing và baseline native](TOOL_SANDBOX_OFFICIAL_RESULTS_WITH_BASELINES_VI.md) trên đúng 73 ID, sau cập nhật Maps. Kết quả 129 chỉ dùng mở rộng khi không có rò rỉ học handbook. Không đổi nhãn routing thành LiteMAS |
| Magentic-One và SkillOrchestra | Giữ cơ chế riêng, một cấu hình mỗi hệ thống. Kiểm tra bản thích nghi API-Bank trong checkout hiện hành, hoàn thiện phần còn thiếu. Học và chọn handbook ngoài test, khóa phiên bản, công bố mọi khác biệt về worker, prompt và budget. Không thay SkillOrchestra native bằng biến thể SkillOrchestra-DM mà không ghi rõ |

Ưu tiên kiểm tra trên đĩa và Git trước khi kết luận một ô chưa có. Lưu nguồn trace, mã băm và lý do giữ hoặc chạy lại từng cột. Nếu cần một đợt đo latency có cùng tải, ghi đó là đợt mới và công khai điểm chất lượng đi kèm. Không chọn lần chạy có điểm cao nhất.

## 8. Thứ tự triển khai cho chat chính

| Bước | Công việc | Điều kiện hoàn thành |
|---|---|---|
| 1 | Kiểm kê commit, nhánh, dữ liệu, checkpoint, prompt, baseline và trace. Lập ma trận v2 riêng | Đủ 19 + 19 + 8 = 46 ô cho một lượt. Ghi rõ trạng thái từng cột và số task còn thiếu |
| 2 | Tích hợp API-Bank SR, bổ sung hai router, hiện thực SR trên ToolSandbox | M1–M4 dùng đúng hợp đồng. Test PASS, ACCEPT, REVISE, trần sửa, batch sai, phản hồi và không rò rỉ đáp án |
| 3 | Hoàn thiện Single, Fixed, Random, Magentic-One, SkillOrchestra | Có cấu hình, phiên bản, ngân sách, tập hợp lệ và seed. Kiểm tra baseline thích nghi có chạy xuyên suốt |
| 4 | Cài cách đo mục 5 và chấm điểm mục 6 | Phát lại trace ngoại tuyến, qua các ví dụ kiểm thử, không tính trùng. Chốt số lượng và cách chọn mẫu chấm mù |
| 5 | Kiểm tra offline hai benchmark, lập dự toán pilot | Báo một bảng USD theo benchmark, gồm phần đã dùng lại, phần cần chạy và dự phòng. Không gọi trả phí khi chưa duyệt |
| 6 | Sau khi có hạn mức, pilot trên API-Bank Train-100 và ToolSandbox validation-13 | Dùng cùng mức song song dự kiến 6 worker, kiểm tra timeout, lệch provider, tốc độ và log. Strict kiểm tra hợp đồng bằng fixture hoặc replay, không dùng điểm test để chỉnh prompt |
| 7 | Chốt dự toán còn lại và khóa v2 trước inference chính | Lưu hash mã, dữ liệu, split, prompt, rubric, cấu hình, handbook và giá. Chốt seed, provider, tier, đồng thời, thứ tự chạy, retry, trần chi và số dư dự phòng |
| 8 | Chạy các ô đã duyệt, xoay thứ tự cấu hình theo task. Khóa trace rồi chấm | Đủ mẫu, đối soát phí, thành công và lỗi. Chỉ thử lại lỗi hạ tầng theo quy tắc đã định, không chạy lại vì điểm thấp |
| 9 | Báo cáo kết quả và kiểm định | Xuất bảng tổng mục 5, bảng ghép cặp và phân tích RQ1–RQ3. Đánh dấu dữ liệu thiếu, thay đổi giao thức và hạn chế ngoại suy |

### Lệnh kiểm tra ban đầu

Chạy từ `routerlab` với Python 3.11 và các phụ thuộc tương ứng. Đây là lệnh kiểm tra v1 và dữ liệu cục bộ. Chỉ chạy nhóm SR sau khi đã tích hợp commit ở mục 2 và chuẩn bị tài sản API-Bank. Các lệnh dưới đây không yêu cầu inference.

```powershell
$env:PYTHONUTF8 = '1'
$env:PYTHONPATH = 'src;scripts'
$env:HF_HUB_OFFLINE = '1'
python -B scripts/verify_litemas_v1.py --benchmark apibank
python -B scripts/verify_litemas_v1.py --benchmark toolsandbox
python -B -m pytest -q -p no:cacheprovider tests/test_litemas_core.py tests/test_experiment_matrix.py
python -B -m pytest -q -p no:cacheprovider tests/test_apibank_structured_regeneration.py
python -B scripts/run_apibank_progress_sr.py --protocol strict --router jev --arm structured
python -B scripts/run_apibank_progress_sr.py --protocol etp --router nemotron --arm structured
```

**Đầu ra mong đợi của đợt cài đặt tiếp theo** gồm mã và kiểm thử v2, manifest có phiên bản, ma trận 46 ô, sổ kiểm tra tái sử dụng, báo cáo pilot khi được duyệt và dự toán trước đợt chính. Tài liệu này chưa xác nhận hoàn thành các đầu việc đó.
