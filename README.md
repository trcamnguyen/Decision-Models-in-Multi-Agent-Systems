# API-Bank · Dynamic routing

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
