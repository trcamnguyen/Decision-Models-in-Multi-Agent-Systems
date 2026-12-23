# Bàn giao thí nghiệm LiteMAS v1

**Phương pháp cải tiến của khóa luận trên API-Bank** là [Jev-LiteMAS + Progress + Structured Regeneration](APIBANK_PROGRESS_SR_VI.md). Chọn `--arm structured` trong runner riêng. Các tài liệu và bảng v1 bên dưới được giữ để đối chiếu.

**Bắt đầu từ [bảng kết quả](../reports/litemas_v1/README.md)** · [Ma trận 51 ô](../reports/litemas_v1/matrix.csv) · [Điểm từng task](../reports/litemas_v1/paired.csv) · [Chi phí theo benchmark](../reports/litemas_v1/budget.csv) · [Biên bản đối chiếu](../reports/litemas_v1/checks.json)

Đây là bản kiểm kê trước khi mở đợt chạy. [Câu hỏi nghiên cứu](LITEMAS_RESEARCH_V1_VI.md), [thiết kế](LITEMAS_FRAMEWORK_V1_VI.md) và [khóa framework](LITEMAS_VERIFICATION_V1_VI.md) giữ nguyên. Chưa có điểm mới do v1 sinh ra. Không dùng tài liệu này làm lệnh chạy hay duyệt tiền.

## 1. Nhóm cần quyết định gì trước đợt chạy?

**Khuyến nghị ưu tiên RQ2 và RQ3.** Chạy mới 36 ô decision model trong cùng đợt, xoay thứ tự cấu hình theo task. Dự kiến 50,00 USD gồm GPU. Dùng lại năm ô decision cũ chỉ giảm khoảng 1,94 USD và phải chấp nhận khác thời điểm, provider, dữ liệu công cụ và phiên bản runner. Giữ điểm kế thừa làm mốc đối chiếu. Không chọn kết quả tốt hơn giữa hai lần.

| Phạm vi một seed, một trial | API-Bank | ToolSandbox | τ² | Tổng USD |
|---|---:|---:|---:|---:|
| Chỉ bổ sung 31 ô decision thiếu | 9,26 | 5,27 | 33,53 | 48,06 |
| Chạy mới 36 ô decision | 10,40 | 6,07 | 33,53 | 50,00 |
| Bổ sung 40 ô thiếu, giữ 11 ô cũ | 24,43 | 5,76 | 52,44 | 82,64 |
| Chạy mới 36 ô decision và bổ sung 9 baseline thiếu | 25,57 | 6,57 | 52,44 | 84,58 |
| Chạy mới cả 51 ô | 25,79 | 13,90 | 54,21 | 93,90 |

Giá trị theo hàng là các phương án thay thế, đã gồm GPU theo giá trị credit. Tổng tính trước làm tròn. Chưa tính học handbook, công cụ bên ngoài và xử lý sự cố. Với phương án giữ 11 ô cũ, dự phòng 30% đưa giá trị ngân sách lên 107,43 USD. Mức này có thể bị vượt nếu baseline native cần nhiều lượt hơn dự kiến.

- **RQ1** dùng năm đối chứng Single, Fixed, Random, Magentic-One và SkillOrchestra. Đề xuất chốt trước một cấu hình so với cả năm, chẳng hạn LiteMAS + Progress với Jev 1.14. Không chọn cấu hình sau khi nhìn điểm. Hai phương pháp native giữ cơ chế điều phối riêng, chỉ kết luận ở cấp hệ thống.
- **RQ2** so sánh sáu cặp model trong từng workflow `routing_only`, `litemas`, `litemas_progress`. Cố định expert, reviewer, pool, điều kiện chạy và đầu vào khả dụng. Mỗi benchmark có ba họ kiểm định RQ2.
- **RQ3** ghép LiteMAS với LiteMAS + Progress trên từng task, cùng decision model. Một họ bốn cặp trên mỗi benchmark. So sánh Routing Only với LiteMAS đo tác động gộp của screening và review.

Bốn checkpoint **dự kiến** là `typesafe/jev-1.14`, `nvidia/nemotron-3.5-decision-8b`, `deepseek/deepseek-v4.1-flash-1214` và `google/gemini-decision-1-20261111`. DeepSeek dùng chat với tập lựa chọn hữu hạn, reviewer riêng vẫn giữ 1214 ở tất cả các nhánh có review. Khi router cũng là 1214, công bố việc hai vai trò dùng cùng họ model. Không tính Gemini Flash FM như router thứ năm. Tính Nemotron theo tier trả phí và lưu riêng tier nếu dùng quota miễn phí. Chưa kiểm tra khả dụng hoặc giá trực tuyến.

## 2. Cách đọc kết quả

Mỗi ô trong `matrix.csv` có khóa `benchmark, method, router`. Cột `planned_checkpoint` là kế hoạch. Tên model thực trả nằm trong `checks.json`. `inherited` là có thể dùng trong bảng lịch sử với điều kiện công bố nguồn. `pending` để trống điểm. `reference` chỉ xuất hiện trong [bảng kiểm kê](../reports/litemas_v1/results.csv) và dữ liệu ghép cặp. Không gán số 0 cho ô chưa chạy.

| Khối | Dùng được | Phạm vi kiểm tra và giới hạn |
|---|---|---|
| [API-Bank](../reports/apibank/README.md) | Single 30, Fixed, Routing Only và LiteMAS với Jev 1.14 | Khớp 242 ID cho mỗi cấu hình. Kiểm tra SHA-256 của 1.210 trace gồm cả Single 10. Phát lại 484 episode động với 8.668 quyết định, đối chiếu trạng thái, chuỗi hành động, câu trả lời và lý do dừng. Dùng phản hồi công cụ và đầu ra đã lưu. Không suy ra model sẽ sinh y hệt khi gọi lại. |
| [ToolSandbox](https://github.com/trcamnguyen/Decision-Models-in-Multi-Agent-Systems/blob/codex/toolsandbox-dynamic-routing/routerlab/docs/TOOL_SANDBOX_OFFICIAL_PROTOCOL_VI.md) | Single cap 7, Magentic-One, SkillOrchestra và E3 của Jev 1.14, Nemotron, Gemini Decisions | Dùng bản Maps Data3. Đối chiếu ID, số dispatch, tool call, chi phí có user simulator và tổng ETP. Với E3 kiểm tra cấu hình worker, pool, giới hạn và model thực trả. Runner cũ cho phép retry một episode, không có retry trong trace đã chọn. E3 chỉ dùng làm Routing Only lịch sử, chưa replay qua controller v1. |
| [τ² Global200](https://github.com/trcamnguyen/Decision-Models-in-Multi-Agent-Systems/blob/codex/tau2-bench/routerlab/docs/TAU2_GLOBAL200_RESULTS_VI.md) | Global Single Dual | Đối chiếu 400 reward native theo ID, domain, worker, 11 mã băm nguồn trong protocol MAS. Có 3.929 route và 285 screen thực trả Jev 1.13, tách 64 lần sửa cùng tác giả. Hai episode MAS không gọi worker vẫn nằm trong mẫu. Điểm 156/200 thuộc Jev 1.13. |

**Đơn vị so sánh.** API-Bank có 242 task đã duyệt. Single dùng tối đa 30 bước, Fixed tối đa 10 hành động × 2 lượt sinh. Các nhánh động có 10 hành động, tối đa 6 lượt sinh mỗi hành động và 30 lượt sinh toàn task. Single 10 và coverage Train-100 chỉ tham khảo. τ² dùng 35 Airline, 85 Retail và 80 Telecom, tối đa 150 bước, 10 lỗi, 900 giây. Giữ Qwen3.5-2B trên L4 và feedback prerequisite. Không gộp pilot hay Official50.

**ToolSandbox** có 43 train, 13 validation và 73 test. Khi so với SkillOrchestra, lọc mọi phương pháp về đúng 73 test. Với các phương pháp không học handbook có thêm bảng 129, dùng giới hạn 12 dispatch, 16 tool call, 7 tool call mỗi dispatch và 600 giây cho các nhánh v1. Magentic-One có đủ 129. SkillOrchestra đạt 8/13 validation, 48/73 test và 56/86 khi gộp hai tập. Validation đã tham gia chọn handbook. Không cộng 73 với 129 hay 86. Điểm 73 của Nemotron được tính trực tiếp từ ID test vì bảng 73 cũ chưa có model này. DeepSeek E3 cũ dùng 1017 với cap 4.096 thay vì cap 256 của profile v1. Pilot Fixed 30 chưa đủ tập chính.

**Giới hạn thẩm định.** Đã đối chiếu bằng chứng với nhãn ETP hiện có, chưa duyệt mù lại từng câu trả lời. Điểm API-Bank và ToolSandbox dùng ETP sau chạy. Scorer cũ và similarity là chỉ số phụ. Không coi tập từng dùng phát triển là test mù. Một số ô lịch sử thiếu log theo chuẩn mới, chỉ tính chỉ số hành vi có đủ mẫu số. Nếu checkpoint thực trả, rubric hoặc điều kiện benchmark thay đổi, giữ ô cũ ở bảng lịch sử và chạy lại cả nhóm liên quan cho so sánh có kiểm soát.

## 3. Cách tính chi phí

Dự toán dựa trên chi phí trace đã lưu, seed 42, một trial. 17 cấu hình trên mỗi benchmark tương ứng 9.651 lượt vì SkillOrchestra ToolSandbox chỉ chạy 73. Có 1.886 lượt kế thừa và 7.765 lượt thiếu. Phần thiếu gồm 61,04 USD API và 21,60 USD GPU. Chi phí GPU có thể trừ vào credit. Đây là giá trị tài nguyên ước tính, chưa phải phí phải thanh toán.

| Thành phần | Mô hình dự toán |
|---|---|
| Decision | Lấy tổng USD router chia tổng triệu token đầu vào trong trace E3. Jev và Nemotron khoảng 0,042, Gemini 0,100, DeepSeek 0,124 USD. DeepSeek dùng tỷ lệ hiệu dụng có cả phí đầu ra của 1017 để xấp xỉ 1214. |
| API-Bank | Giữ phí sinh của từng workflow Jev, thay phí decision theo số token đầu vào. Routing Only có 3,724 triệu và LiteMAS có 7,446 triệu token quyết định. |
| ToolSandbox | Bắt đầu từ E3 theo model. Ước lượng input screening bằng 1,2 lần input worker để tính thêm schema và proposal. Giả định 20% cần review và tăng 10% phí ngoài router do sửa. |
| τ² | Dùng caller và judge của Global200 MAS, cộng phí route theo 11,894 triệu input. LiteMAS thêm 2,158 triệu input screening và phí review. GPU tính 2,70 USD credit quan sát cho 400 episode, chia đều 1,35 USD mỗi ô 200 task. Chênh lệch số dư OpenRouter và phí trace lịch sử chưa phân bổ được. |
| Progress | Nhân phần API của LiteMAS với 1,1847 theo tỷ số chi phí quy đổi toàn trả phí của [Train-100](../reports/apibank/nemotron_train100/summary.csv). Áp dụng ngoài API-Bank là giả định. |
| Fixed và Random còn thiếu | Nhân 1,25 với phí sinh Routing Only trên API-Bank, bình quân E3 trừ phí router trên ToolSandbox hoặc phí API Single trên τ². |
| Magentic-One và SkillOrchestra còn thiếu | Quy đổi phí orchestrator quan sát từ ToolSandbox theo số task rồi cộng phí sinh API-Bank hoặc phí API Single τ². Hai baseline này có độ bất định cao nhất vì chưa đo trên hai môi trường đích. |

**Chi phí học tách riêng.** Riêng rollout huấn luyện SkillOrchestra trên 43 task ToolSandbox từng tốn 2,09 USD, chưa gồm tổng hợp, chọn handbook và validation. Không thu phí lại cho kết quả đã có. API-Bank và τ² cần tập fit và validation ngoài cohort chính trước khi báo điểm SkillOrchestra. Chưa chốt kích thước hay số lần học nên chi phí này chưa xác định. RapidAPI, công cụ online, sửa lỗi hạ tầng, chấm thủ công và phí ngoài trace cũng chưa nằm trong dự toán.

## 4. Quy trình bàn giao

1. **Chuẩn bị** — Lọc `matrix.csv` theo phương án đã chốt. Đóng manifest của từng đợt với mã băm framework và cohort, split, seed, model, provider, tier, ngưỡng chi, policy retry, định nghĩa Fixed và phân phối Random trên lựa chọn hợp lệ. Tách riêng dữ liệu học và kiểm tra trùng task cho SkillOrchestra. Xác nhận adapter native, công cụ và quota trước khi chạy.
2. **Thực thi** — Dùng [điểm vào v1](../src/routerlab/litemas/frozen.py) qua `prepare(benchmark, mode)` cho ba workflow. Các baseline có runner riêng. Ghi trace, model thực trả, thời gian và chi phí theo vai trò vào thư mục mới. Kiểm tra log đầu đợt, dừng khi sai checkpoint hoặc sắp vượt hạn mức. Chỉ thử lại lỗi hạ tầng chưa chấm.
3. **Đánh giá** — Khóa log, chấm ETP hoặc lấy reward native. Ghép theo benchmark, split và task, công khai cặp thiếu. Tính chênh lệch điểm phần trăm, thắng/thua/hòa, bootstrap ghép cặp theo cụm nếu cùng nguồn, McNemar khi phù hợp và hiệu chỉnh Holm theo [giao thức](LITEMAS_RESEARCH_V1_VI.md). Không tổng hợp tỷ lệ thành một accuracy chung cho ba benchmark.
4. **Báo cáo** — Trong `paired.csv` chọn đúng một split trước khi đếm. Với dữ liệu mới, lưu phiên bản riêng, đính kèm protocol, nguồn từng ô và bảng so sánh. Không trộn hai lần chạy cùng task vào một mẫu.

### Tái tạo bảng kiểm kê ngoại tuyến

Nếu chỉ nhận mã và báo cáo, chạy `python -B tests/test_experiment_matrix.py` từ thư mục `routerlab`. Hai kiểm thử độc lập tính lại điểm, chi phí, số task, kiểm tra ID trùng và quan hệ giữa các split từ CSV. Không cần các thư mục trace để kiểm tra tính nhất quán của bảng.

Chạy từ `routerlab` trên máy lưu bản gốc. Cần trace trong `runs/apibank`, `runs/toolsandbox`, các thư mục freeze ToolSandbox và `runs/tau2_global`. Đường dẫn lịch sử ToolSandbox lấy từ plan cục bộ. Nếu chỉ có repository, dùng CSV đã xuất để phân tích. Script ghi lại các bảng kiểm kê sau khi kiểm tra, không gọi dịch vụ hay sửa nhãn.

```powershell
$env:PYTHONUTF8 = '1'
$env:PYTHONPATH = 'src;scripts'
$api = 'runs/apibank/venv/Scripts/python.exe'
& $api -B scripts/verify_litemas_v1.py
& $api -B scripts/build_experiment_matrix.py
```
