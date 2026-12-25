# LiteMAS v2 · API-Bank và ToolSandbox

[Báo cáo khóa luận](routerlab/reports/thesis_ai_s42/README.md) · [Ma trận 48 ô](routerlab/reports/thesis_ai_s42/matrix.csv) · [Thẩm định ETP bằng AI](routerlab/reports/thesis_ai_s42/AUDIT_VI.md) · [Tái lập offline](routerlab/reports/thesis_ai_s42/REPRODUCE_VI.md) · [Hướng dẫn nhóm](routerlab/docs/LITEMAS_CURRENT_VI.md)

Nhánh tổng hợp seed 42 gồm 20 cấu hình ETP API-Bank, 19 cấu hình ETP ToolSandbox và 9 cấu hình Strict. Hai tác tử AI chấm độc lập toàn bộ 6.227 trường hợp ETP và tác tử thứ ba phân xử 59 bất đồng. Chưa có kiểm định bằng người thật. Các tài liệu dưới đây giữ mốc công bố trước khi chấm lại.

# API-Bank · Dynamic routing

## Kết quả API-Bank hiện hành

[Bảng ETP-242, Strict-447 và chi phí](routerlab/reports/apibank/RESULTS_V2.md) · [CSV chính](routerlab/reports/apibank/thesis/API-Bank_Results.csv) · [Hướng dẫn và kiểm tra ngoại tuyến](routerlab/APIBANK_VI.md)

Bảng chính gồm 18 cấu hình ETP và 11 cấu hình Strict, bao gồm Magentic-One và SkillOrchestra. Điểm ETP còn chờ chấm mù độc lập. Các tài liệu dưới đây lưu lại các mốc nghiên cứu trước đó.

**Phương pháp cải tiến của khóa luận trên API-Bank** là [Jev-LiteMAS + Progress + Structured Regeneration](routerlab/docs/APIBANK_PROGRESS_SR_VI.md). Chọn `--arm structured` trong runner riêng. Các tài liệu và bảng v1 bên dưới được giữ để đối chiếu.

## LiteMAS v1 và Progress Features

[Hướng dẫn cho nhóm](routerlab/docs/LITEMAS_TEAM_VI.md) · [Ma trận và dự toán](routerlab/reports/litemas_v1/README.md) · [Thiết kế v1](routerlab/docs/LITEMAS_FRAMEWORK_V1_VI.md) · [Kiểm tra ngoại tuyến](routerlab/APIBANK_VI.md)

Xem [Train-100](routerlab/validation/apibank_train100/README.md), [kết quả Nemotron](routerlab/reports/apibank/nemotron_train100/README.md) và [phân tích hành vi theo cặp](routerlab/reports/apibank/nemotron_train100/behavior/README.md). Chỉ số bao phủ trên tập phát triển khác với End Task Pass trên 242 nhiệm vụ. Các ô kế thừa trong ma trận ghi nhận kết quả lịch sử.

## Báo cáo API-Bank 242

[Báo cáo khóa luận](routerlab/reports/apibank/README.md) · [Hướng dẫn chạy](routerlab/APIBANK_VI.md) · [Mã nguồn](routerlab/src/routerlab/apibank) · [Thẩm định ground truth](output/apibank_ground_truth_20261218/BAO_CAO_VI.md)

Nhánh này đánh giá điều phối động với Jev 1.14 và các tác tử Qwen3.5-9B trên cùng 242 nhiệm vụ API-Bank. Hai đối chứng là tác tử đơn và hệ hai tác tử theo thứ tự cố định. Các kết quả được chấm sau thực thi theo End Task Pass.

| Phương pháp | Đạt | ETP |
|---|---:|---:|
| Single Agent · 30 bước | 141/242 | 58,26% |
| Fixed | 158/242 | 65,29% |
| Jev Routing-only | 166/242 | 68,60% |
| Jev-LiteMAS | 177/242 | 73,14% |

Cả hai hệ động vượt Single Agent có ý nghĩa thống kê. Khi so với Fixed, chỉ LiteMAS đạt ngưỡng 5% sau hiệu chỉnh Holm. So sánh giữa các mô hình quyết định sẽ được thực hiện ở giai đoạn sau.

Từ thư mục gốc của nhánh, dùng Python 3.11 và NumPy để chạy lại phân tích ngoại tuyến.

```bash
python routerlab/reports/apibank/analyze.py
```

[Bảng ghép cặp](routerlab/reports/apibank/paired.csv) · [Kết quả kiểm định](routerlab/reports/apibank/comparisons.csv) · [Nhãn và số đếm từng nhiệm vụ](routerlab/reports/apibank/episodes.csv)
