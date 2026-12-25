# LiteMAS · Trạng thái thực nghiệm khóa luận

> **Mốc chấm AI seed 42.** [Báo cáo ba câu hỏi nghiên cứu](../thesis_ai_s42/README.md) · [Ma trận 48/48](../thesis_ai_s42/matrix.csv) · [Kiểm định ETP](../thesis_ai_s42/AUDIT_VI.md). Đã thẩm định bằng AI 4.840 hồ sơ API-Bank và 1.387 hồ sơ ToolSandbox. Giữ riêng 9 ô Strict và 2 đối chứng Strict bổ sung. Bốn ô API-Bank có điều kiện chạy lịch sử. Không sử dụng nhãn sơ bộ của các mốc dưới đây để thay kết quả mới.

[Ma trận mốc ts-review-1](matrix.csv) · [Kết quả API-Bank trước bổ sung baseline](../apibank/RESULTS_V2.md) · [Kết quả ToolSandbox](../toolsandbox_sr_v21/test_review1/README.md) · [Dự toán ToolSandbox cũ](toolsandbox_budget.csv) · [Bàn giao](../../docs/LITEMAS_CURRENT_VI.md)

Đây là bảng tại mốc ts-review-1. Ma trận 46 ô v2 trong thư mục `litemas_v2` là bản kiểm kê trước thực nghiệm. Bảng này thêm hai ô đối chứng A1 dùng LLM trên API-Bank và giữ hai ô M3 ToolSandbox ở trạng thái hoãn. Trong 48 ô theo dõi, 36 ô có điểm tại mốc này, gồm 4 ô API-Bank lịch sử. Có 10 ô đang thiếu tại mốc đó và 2 ô hoãn.

| Giao thức | Có điểm | Còn thiếu | Hoãn | Phạm vi |
|---|---:|---:|---:|---|
| API-Bank ETP | 18 | 2 | 0 | 242 task. Magentic-One và SkillOrchestra chưa chạy |
| API-Bank Strict | 9 | 0 | 0 | 447 điểm dự đoán lời gọi API |
| ToolSandbox ETP | 9 | 8 | 2 | 73 task test. Bảng chính dự kiến 17 cấu hình |

Bốn kết quả lịch sử API-Bank được giữ theo quyết định nghiên cứu trước đó. Xem dấu † trong [bảng API-Bank](../apibank/RESULTS_V2.md). Việc thay adapter hội thoại ToolSandbox không làm mất hiệu lực các kết quả API-Bank. Đợt dự toán này chỉ xét ToolSandbox.

## ToolSandbox · Số task đạt trên 73

| Phương pháp | Không dùng decision model riêng | Jev 1.14 | Nemotron | Gemini Decisions | DeepSeek |
|---|---:|---:|---:|---:|---:|
| Single | 45 | — | — | — | — |
| Fixed | Chạy lại | — | — | — | — |
| Random | Chạy lại | — | — | — | — |
| Magentic-One | Chạy lại | — | — | — | — |
| SkillOrchestra | Chạy lại | — | — | — | — |
| M1 Routing Only | — | Chạy lại | Chạy lại | Chạy lại | Chạy lại |
| M2 LiteMAS Core | — | 49 | 49 | 54 | 53 |
| M3 LiteMAS + Progress | — | Hoãn | Hoãn | — | — |
| M4 LiteMAS + Progress + SR | — | 56 | 52 | **59** | 57 |

Điểm ToolSandbox hiện là ETP 1.1 sơ bộ, chờ hai phiếu độc lập và phân xử. Dấu — là ngoài thiết kế. Tám ô cần chạy lại có điểm cũ ở cột `historical_passed` của CSV để truy vết. Các điểm cũ không tham gia so sánh chính với 9 ô vừa khóa.

## Dự toán lịch sử của ToolSandbox trước khi đồng bộ hai baseline DeepSeek

| Cấu hình | Episode | Cơ sở kiểm tra | Ước tính USD | Cộng 30% USD |
|---|---:|---|---:|---:|
| Fixed | 73 | 58 câu trả lời cuối theo luồng cũ | 0,384 | 0,500 |
| Random seed 42 | 73 | 38 câu trả lời cuối theo luồng cũ | 0,438 | 0,569 |
| M1 Jev 1.14 | 73 | 64 câu trả lời cuối theo luồng cũ | 0,205 | 0,267 |
| M1 Nemotron | 73 | 67 câu trả lời cuối theo luồng cũ | 0,151 | 0,196 |
| M1 Gemini Decisions | 73 | 69 câu trả lời cuối theo luồng cũ | 0,200 | 0,261 |
| M1 DeepSeek | 73 | 67 câu trả lời cuối theo luồng cũ | 0,162 | 0,210 |
| **Sáu cấu hình dùng chung workflow** | **438** | **363 episode có thể phát sinh lượt user** | **1,540** | **2,002** |
| Magentic-One | 73 | 16 task vượt 7 tool call trong một lượt | 3,301 | 4,292 |
| SkillOrchestra | 73 | 5 task vượt 7 tool call trong một lượt | 1,197 | 1,556 |
| **Tất cả** | **584** | **8 cấu hình** | **6,039** | **7,851** |

- Fixed và Random dùng chi phí của từng dòng cũ nhân tỷ số thực trả Single mới/cũ, khoảng 1,92. M1 dùng tỷ số M2 mới/cũ cùng router, khoảng 1,22–1,46. Đây là hệ số dự toán, bao gồm cả khác biệt nhà cung cấp, độ dài và hành vi. M1 không chạy screening hay reviewer.
- Hai hệ native lấy chi phí lịch sử trên đúng 73 ID, giữ nguyên handbook đã chọn và giả định đơn giá tương tự. Tác động của cap 7 lên số lượt điều phối chưa xác định. Rà soát lại checkpoint orchestrator và khả năng gọi dịch vụ khi có quyết định chạy.
- Tổng tính từ số chưa làm tròn. Dự phòng 30% là lựa chọn lập ngân sách. Có thể làm tròn lên 2,01 USD cho sáu dòng hoặc 7,86 USD cho toàn bộ. Không gồm số dư tối thiểu 0,16 USD, phí ngoài OpenRouter, huấn luyện lại handbook, pilot, M3 hoặc các đợt trước. Chưa có khoản chi mới.
- Nếu chỉ so các decision model trong M2 và M4, dữ liệu hiện có đã đủ cho so sánh mô tả. Để đối chiếu thêm Routing Only và baseline tĩnh trong cùng điều kiện, ưu tiên sáu dòng đầu. Hai hệ native có thể để ở phụ lục lịch sử nếu chưa đủ ngân sách. Không lấy 57 hoặc 68 task đạt cap để đại diện bộ 73.

## Cách đọc dữ liệu và tạo lại bảng

`provisional` là ETP sơ bộ, `historical` là điểm API-Bank cũ được giữ có điều kiện, `accuracy` là Strict ACC, `rerun` là ToolSandbox khác điều kiện, `pending` là API-Bank chưa có kết quả và `deferred` là M3 ToolSandbox hoãn. Tỷ lệ ở thang 0–1. Cột `paid_usd_total` là chi phí thực trả cả cấu hình, để trống khi thiếu số so sánh được. Không gộp ETP và Strict hoặc hai benchmark thành một tỷ lệ.

Từ `routerlab`, dùng môi trường nghiên cứu có `src` và `scripts` trên đường dẫn import. Chạy `python -B scripts/report_thesis_status.py` để kiểm tra ID, đối chiếu các trace cũ và xuất hai CSV từ các nguồn hiện hành. Script này là bản chụp tiến độ sau đợt ts-review-1. Khi có một đợt khác, tạo phiên bản mới của bảng và bổ sung nguồn, không sửa dữ liệu khóa cũ.
