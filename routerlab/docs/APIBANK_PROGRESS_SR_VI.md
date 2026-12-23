# API-Bank · Jev-LiteMAS + Progress + Structured Regeneration

Phương pháp cải tiến của khóa luận là **Jev-LiteMAS + Progress + Structured Regeneration (SR)**. Trong lệnh chạy, chọn `--arm structured`. Jev-LiteMAS là kiến trúc điều phối. Có thể thay mô hình quyết định tại cả ROUTE và SCREEN bằng Jev 1.14 hoặc Nemotron 3.5 Decision 8B. Ba vai trò Proposer, Binder và Verifier dùng chung Qwen3.5-9B. DeepSeek V4.1 Flash 1214 làm reviewer.

Đây là bản triển khai dựa trên [mô tả công khai của Jev-LiteMAS](https://arxiv.org/html/2610.21411v2). Bộ vai trò, cách biểu diễn trạng thái và cách chuyển JSON thành lời gọi là lựa chọn của nhóm. Phạm vi xác minh SR trong tài liệu này là API-Bank. [LiteMAS v1](LITEMAS_FRAMEWORK_V1_VI.md) được giữ nguyên để đối chứng.

## Cơ chế

1. Expert tạo bản nháp. [Progress](../src/routerlab/apibank/progress.py) bổ sung cho SCREEN và ROUTE số lần lặp, thay đổi đối số, tình trạng schema, dấu hiệu thực thi lỗi và ngân sách còn lại. Expert và reviewer vẫn nhận lịch sử, bản nháp và phản hồi theo giao thức của từng bài đo.
2. SCREEN chọn PASS hoặc ESCALATE. PASS và ACCEPT cho phép workflow tiếp tục. ROUTE quyết định chuyển expert hay STOP.
3. Sau REVISE, nếu còn lượt sửa và ngân sách, [chính expert đã tạo bản nháp](../src/routerlab/apibank/structured_regeneration.py) nhận phản hồi và danh sách tên hành động theo thứ tự hiển thị. Expert sinh lại toàn bộ hành động dạng `{"action_id": 0, "arguments": {"name": "demo"}}`. Chỉ số bắt đầu từ 0.
4. [Bộ chuyển đổi](../src/routerlab/apibank/action_edit.py) kiểm tra cấu trúc JSON, ánh xạ ID sang tên, dựng lời gọi và kiểm tra khả năng đọc lại. Nếu đầu ra bị cắt hoặc sai định dạng, bản thô được giữ lại để SCREEN xét tiếp. Bộ chuyển đổi không đoán tham số, không chứng nhận tính đúng nghiệp vụ và không tự thực thi.
5. Bản sửa quay lại SCREEN. SR không kích hoạt trực tiếp từ lỗi môi trường. Không dùng Dynamic Action Masking. Mỗi bản sửa và mỗi lượt reviewer đều tính vào ngân sách sinh.

| `--arm` | Progress | Cách xử lý sau REVISE |
|---|---|---|
| `core` | Không | Dùng prompt thường |
| `progress` | Có | Dùng prompt thường |
| `instruction` | Có | Thêm chỉ dẫn sửa, giữ cú pháp gọi API |
| `structured` | Có | Chỉ dẫn sửa và tái sinh JSON có ID |

## Chạy từ thư mục routerlab

Cài môi trường và dữ liệu theo [hướng dẫn API-Bank](../APIBANK_VI.md). Dùng Python 3.11. Các lệnh sau chỉ kiểm thử và chuẩn bị đầu vào cục bộ khi đã có dữ liệu.

```powershell
$env:PYTHONUTF8 = '1'
$env:PYTHONPATH = 'src;scripts'
python -B scripts/verify_litemas_v1.py --benchmark apibank
python -B -m pytest -q -p no:cacheprovider tests/test_apibank_structured_regeneration.py
python -B scripts/run_apibank_progress_sr.py --protocol strict --router jev --arm structured
python -B scripts/run_apibank_progress_sr.py --protocol etp --router nemotron --arm structured
```

- [Runner](../scripts/run_apibank_progress_sr.py) mặc định chỉ kiểm tra dữ liệu. `--key L1-000-002` chọn một điểm Strict và `--key L1-000` chọn một hội thoại ETP. Chọn `--expert deepseek` để chạy đối chứng LLM. Mặc định là `qwen`.
- Để thu trace mới, thiết lập `OPENROUTER_API_KEY` trong môi trường và thêm `--run --max-usd N` với N là trần USD tích lũy riêng của cấu hình. Chạy tuần tự, giữ tối thiểu 0,16 USD theo sổ phí. Khi chọn các nhiệm vụ ETP có Dictionary hoặc Translate, cần thêm `--online-tools` để cho phép dịch vụ ngoài. Tránh chạy hai tiến trình cùng cấu hình.
- Dữ liệu mới nằm trong `runs/apibank/thesis_sr/`, tách theo giao thức, router, expert, arm và biến thể prompt. Nhật ký dùng để phục hồi lượt bị ngắt trong cùng cấu hình. Giữ bí mật khóa API và lưu trace riêng. Kiểm tra phí chưa đối soát trước khi tiếp tục một đợt bị gián đoạn.
- Với Strict, sau khi thu đủ trace, thay `--run --max-usd N` bằng `--score` và giữ nguyên các lựa chọn cấu hình. Thêm `--example` cho biến thể prompt trên Strict ở B6/B7. Đây là đối chứng thăm dò sau khi quan sát lỗi, tách khỏi phương pháp chính.
- Với ETP, runner chỉ thu và khóa trace. Cần [kiểm chứng mục tiêu sau thực thi](APIBANK_ETP_V1_VI.md) theo [manifest 242 task](../manifests/apibank_etp_s42_242.json). Một lượt Finish không đủ để xác nhận đạt ETP.

## Kết quả lịch sử

| ID | Router | Expert | Arm | Strict đúng /447 | ETP đạt /242 |
|---|---|---|---|---:|---:|
| A1 | Jev | DeepSeek | core | 283 | 188 |
| A2 | Jev | Qwen | core | 253 | 177 |
| A5 | Jev | Qwen | structured | 267 | 190 |
| B3 | Nemotron | Qwen | progress | 247 | 182 |
| B4 | Nemotron | Qwen | instruction | 244 | 191 |
| B5 | Nemotron | Qwen | structured | 250 | 193 |
| B6 | Nemotron | Qwen | progress + example | 263 | — |
| B7 | Nemotron | Qwen | structured + example | 266 | — |

Strict dự đoán một lời gọi từ lịch sử tham chiếu, tối đa 6 lượt sinh kể cả review. [Manifest Strict](../manifests/apibank_jev_s42.json) gồm 150 hội thoại, 447 điểm, khác quy mô 445 điểm của bài báo. ETP cho phép 10 hành động và tối đa 30 lượt sinh trong cả nhiệm vụ, tối đa 6 lượt mỗi hành động. Chỉ ETP có Finish. Hai cột có mẫu và đơn vị khác nhau. Dấu gạch ngang biểu thị chưa chạy.

Bảng tóm tắt các đợt cũ, mỗi ô một lượt chạy. Tập dữ liệu đã được xem trong quá trình phát triển. Phần phân xử ngữ nghĩa ETP chưa được chấm mù độc lập. Khi thay riêng SR với cùng router và prompt, so sánh B3 với B5 hoặc B6 với B7. B4 với B5 kiểm tra phần bổ sung so với chỉ dẫn sửa. A2 với A5 thay đổi đồng thời Progress và SR.

Bản đóng gói được đối chiếu ngoại tuyến bằng nhật ký riêng của A5, B5, B7 trên Strict và A5, B5 trên ETP. Kiểm tra khớp yêu cầu và bản dự đoán từ trạng thái đã lưu. Việc này không tái thẩm định các phán quyết ETP hoặc đảm bảo lần gọi mới cho đầu ra giống hệt.
