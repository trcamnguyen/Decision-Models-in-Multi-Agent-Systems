# API-Bank · Hướng dẫn thực nghiệm

## Bản công bố API-Bank

[Bảng chính và ghi chú phương pháp](reports/apibank/RESULTS_V2.md) · [CSV dùng cho khóa luận](reports/apibank/thesis/API-Bank_Results.csv) · [Đợt bổ sung 15 ô](reports/apibank/v2_remaining/README.md)

Bảng chính gồm 18 cấu hình ETP và 11 cấu hình Strict. Hai hàng M3 chỉ có trong bảng mở rộng. Các bảng v1, kế hoạch chi phí và ma trận trong `reports/litemas_v2` là mốc lịch sử. Hai baseline dùng DeepSeek điều phối có kết quả ở đợt riêng, sau mốc khóa v2 ban đầu.

### Kiểm tra bản công bố

Từ thư mục `routerlab` trên Python 3.11, hai lệnh sau chỉ dùng thư viện chuẩn và tệp trong Git.

```powershell
python -B scripts/prepare_apibank_snapshot.py
python -B scripts/verify_apibank_results.py
```

Lệnh đầu dựng lại tệp phân công nội bộ từ bảng đã ghép cặp và đối chiếu mã băm 59 tệp v1 cùng 82 tệp v2. Không gửi tệp phân công cho người chấm. Một số mô-đun, lịch chạy và số liệu lịch sử ToolSandbox xuất hiện vì chúng thuộc khóa dùng chung. Lệnh sau đối chiếu 9.757 điểm đã lưu với 31 ô, kiểm tra ID, mẫu số và mã băm. Việc này không thay thế chấm mù hay thực thi lại bằng mô hình.

- [Hướng dẫn v2](docs/LITEMAS_V2_HANDOFF_VI.md) và [kiểm kê ngoại tuyến](docs/LITEMAS_V2_OFFLINE_VI.md) giữ nguyên theo khóa gốc. Bản kiểm tra toàn bộ môi trường `verify_litemas_v2.py` còn cần dữ liệu cục bộ của các benchmark, gồm bản phát lại tham chiếu.
- [Bộ thu thập 15 ô](scripts/collect_bank_series.py), [kiểm tra](scripts/audit_bank_series.py) và [báo cáo](scripts/report_bank_series.py) dùng các cấu hình trong [v2.json](configs/litemas/v2.json). Bản v1 và runner SR độc lập vẫn có thể tra cứu bên dưới.
- [Magentic-One](docs/APIBANK_MAGENTIC_CONTROL_VI.md) và [SkillOrchestra](docs/APIBANK_SKILLORCHESTRA_PLAN_VI.md) có [kiểm thử chung](tests/test_bank_controls.py). Cần AutoGen AgentChat 0.7.5 và [SkillOrchestra đúng phiên bản](https://github.com/jiayuww/SkillOrchestra/tree/be0603bc29f4656a1c301c2a5d78dc6f1d7a5bd4) trên PYTHONPATH. Mã điều phối nằm trong [bank_controls.py](scripts/bank_controls.py), [bank_skill_learning.py](scripts/bank_skill_learning.py) và [bank_skill_control.py](scripts/bank_skill_control.py).
- [Strict Magentic-One](runs/apibank/magentic_strict447_v1/native_final.py) và [Strict SkillOrchestra](runs/apibank/skillorchestra_ds_80_v1/strict_skill.py) đi kèm kết quả. Các script thu thập trong `runs/apibank` lưu lại quy trình từng đợt. Một số dùng dịch vụ trả phí, truy cập nhật ký riêng hoặc cần checkout lịch sử `paper-apibank`. Không chạy chúng để xác minh bảng.
- Bản công bố không chứa khóa API, số dư, nhật ký hội thoại thô hay môi trường Python. Mã băm của bản đối soát chi phí 15 ô được tính lại sau khi ẩn số dư. Các tệp điểm giữ nguyên. Nếu cần tái lập môi trường đầy đủ, xem cấu hình và yêu cầu dữ liệu của từng runner.

**Phương pháp cải tiến của khóa luận trên API-Bank** là [Jev-LiteMAS + Progress + Structured Regeneration](docs/APIBANK_PROGRESS_SR_VI.md). Chọn `--arm structured` trong runner riêng. Các tài liệu và bảng v1 bên dưới được giữ để đối chiếu.

## LiteMAS v1 và Train-100

[Thiết kế và các điểm vào v1](docs/LITEMAS_FRAMEWORK_V1_VI.md) · [Tập phát triển](validation/apibank_train100/README.md) · [Kết quả Nemotron](reports/apibank/nemotron_train100/README.md) · [Phân tích hành vi](reports/apibank/nemotron_train100/behavior/README.md)

Từ thư mục `routerlab`, sau khi cài các gói trong `configs/apibank/requirements.txt`, có thể kiểm tra bản Git bằng PowerShell mà không gọi mô hình.

```powershell
$env:PYTHONUTF8 = '1'
$env:PYTHONPATH = 'src;scripts'
python -B scripts/verify_litemas_v1.py --benchmark apibank
python -B -m pytest -q -p no:cacheprovider tests/test_litemas_core.py tests/test_experiment_matrix.py (Get-ChildItem tests/test_apibank*.py).FullName
```

Khóa v1 kiểm tra chung 59 tệp nên nhánh này chứa cả các phụ thuộc đã khóa của ToolSandbox và τ². Các lệnh trên chỉ cần môi trường API-Bank. Phát lại trace lịch sử hoặc dựng lại ma trận từ đầu cần kho trace riêng. Dùng `prepare("apibank", mode)` để chạy giao thức v1. Runner ở mục 3 và biến thể masking phục vụ các thí nghiệm trước đó.

[Ma trận ba benchmark](reports/litemas_v1/README.md) · [Hướng dẫn cho nhóm](docs/LITEMAS_TEAM_VI.md). Bảng kế thừa dùng Single 30 và 242 task đã duyệt. Train-100 chỉ dùng phát triển.

[Báo cáo khóa luận](reports/apibank/README.md) · [Kết quả từng task](reports/apibank/paired.csv) · [Kiểm định](reports/apibank/comparisons.csv) · [Tập 242 task](manifests/apibank_etp_s42_242.json) · [Thẩm định tham chiếu](../output/apibank_ground_truth_20261218/BAO_CAO_VI.md)

## 1. Tính lại các bảng, không gọi mô hình

Từ thư mục `routerlab`, dùng Python 3.11 và NumPy. Không cần khóa API, dữ liệu upstream hoặc GPU.

```bash
python -m pip install numpy==2.4.6
python reports/apibank/analyze.py
```

Đầu vào là [episodes.csv](reports/apibank/episodes.csv), 1.210 dòng gồm bốn cấu hình chính và một lần chạy Single Agent 10 bước. Script kiểm tra tập ghép cặp, nhãn và giới hạn ngân sách, rồi ghi lại `paired.csv`, `summary.csv` và `comparisons.csv`. Trong các bảng, `jev` chỉ LiteMAS và `route_only` chỉ định tuyến không có sàng lọc hoặc phản hồi. `single30` là đối chứng chính, `single10` dùng để phân tích độ nhạy.

| Cột trong episodes.csv | Diễn giải |
|---|---|
| episode, level, group, origin | Mã nhiệm vụ, cấp độ, loại yêu cầu và đợt tuyển mẫu |
| family | Tập tên API tham chiếu, bỏ ToolSearcher và GetUserToken |
| etp, reason, stop | Nhãn nhị phân, căn cứ chấm và lý do dừng thực thi |
| actions, errors | Số hành động môi trường kể cả Finish và số hành động có ngoại lệ |
| generations, decisions | Số lượt sinh gồm review và số quyết định Jev gồm screen với next_action |
| proposer, binder, verifier, review | Số lượt sinh theo từng vai trò |
| escalate, revise, accept | Số lần yêu cầu kiểm tra, yêu cầu sửa và chấp nhận |
| actions_rewritten_after_feedback | Số bước có bản nháp ngay sau REVISE khác bản bị yêu cầu sửa |
| first_stop, changed_action | Số bước STOP ngay sau bản đầu và số bước thực thi câu lệnh khác văn bản bản đầu |
| usd, trace_sha256 | Phí ghi nhận bằng USD và SHA-256 của nhật ký gốc |

Các trường mô tả hoạt động được tổng hợp từ nhật ký đã khóa bằng [script xuất dữ liệu](scripts/export_apibank_thesis.py). Nhật ký gốc có nội dung yêu cầu, thông tin xác thực mô phỏng và thông tin dịch vụ nên được lưu riêng. Bảng đủ để tính lại thống kê từ nhãn, chưa đủ để chấm lại độc lập. Phân tích được thực hiện sau khi thu kết quả.

## 2. Kiểm thử và nạp dữ liệu

Thực hiện trong môi trường Python riêng. Dùng Git và Python 3.11. Các lệnh dưới đây dành cho PowerShell, chạy từ `routerlab`. Trên Linux có thể dùng `export PYTHONPATH="$PWD/src:$PWD/scripts"` thay dòng đầu.

```powershell
$env:PYTHONPATH = "$(Resolve-Path src);$(Resolve-Path scripts)"
$env:PYTHONUTF8 = "1"
python -m pip install -r configs/apibank/requirements.txt
python -m pytest -q tests
python scripts/setup_apibank.py
python -m pytest -q tests
python scripts/run_apibank_public.py --method jev
```

Ba kiểm thử tích hợp cần dữ liệu thực và sẽ được bỏ qua khi thiếu tài nguyên. Bước setup tải các phiên bản [đã cố định](src/routerlab/apibank/data.py) của API-Bank, Level 3, MiniLM và tài nguyên NLTK. Các tệp JSONL gốc của đợt mở rộng được kiểm tra theo byte với xuống dòng CRLF. Script setup của nhánh này dùng cấu hình Git cục bộ cho riêng thư mục upstream khi khởi tạo. Khi đủ đầu vào, lệnh cuối kiểm tra đủ 161 L1, 41 L2, 40 L3 và tạo trạng thái công khai. Chạy không kèm `--run` không gửi yêu cầu suy luận.

## 3. Thu lượt chạy mới khi có ngân sách

[Điểm vào cho tập 242 task](scripts/run_apibank_public.py) dùng chung mô-đun thực thi với thí nghiệm. Mỗi lần chọn một trong `single30`, `fixed`, `route_only`, `jev`, `single10`. Dùng `--episode L1-000` để chọn một task. Khi chủ động thu dữ liệu trả phí, đặt `OPENROUTER_API_KEY` trong môi trường và thêm `--run --max-usd N` với N là ngân sách USD cho phương pháp đó. Khi chạy cả tập phải thêm `--online-tools` để cho phép Dictionary và Translate gọi dịch vụ ngoài. Chỉ dùng dữ liệu mô phỏng của bộ thử nghiệm.

Bộ kiểm soát chi tiêu giữ ngưỡng dự phòng 0,16 USD và kiểm tra trước yêu cầu. Số tiền nhà cung cấp ghi nhận có thể cập nhật trễ. Các lượt chạy mới lưu tại `runs/apibank/public_242/<method>`. Lệnh chạy lại bỏ qua task đã có kết quả cùng cấu hình. Không trộn các đợt khác giao thức vào cùng thư mục. Khi hoàn thành, đối chiếu mã băm trước khi đánh giá [ETP](docs/APIBANK_ETP_V1_VI.md) trên thao tác, trạng thái và câu trả lời. Với tập 242, áp dụng ngân sách trong [báo cáo](reports/apibank/README.md) thay cho giới hạn pilot. Cần phân xử các trường hợp ngữ nghĩa trước khi tổng hợp. Tuyệt đối không lấy nhãn cũ áp cho các trace mới.

## 4. Phạm vi mã nguồn

- [Môi trường](src/routerlab/apibank/episode.py) cung cấp đầu vào công khai và thực thi hành động. [Luồng điều phối](src/routerlab/apibank/workflow.py) chọn vai, kiểm tra, sửa và dừng. [Giới hạn sinh](src/routerlab/apibank/etp30.py) áp dụng trên cả nhiệm vụ. [Backend Jev 1.14](scripts/run_apibank_b30.py) thay cấu hình Jev 1.13 của pilot.
- [Thiết kế](docs/APIBANK_JEV_LITEMAS_DESIGN_VI.md), [kế hoạch](docs/APIBANK_JEV_LITEMAS_PLAN_VI.md), [thẩm định scorer](docs/APIBANK_SCORER_AUDIT_VI.md) và các báo cáo pilot mô tả các giai đoạn trước, có mẫu số và ngân sách riêng. CLI `python -m routerlab.apibank` phục vụ bài toán dự đoán từng lời gọi.
- Các script thu, kiểm tra và tổng hợp lịch sử có hậu tố `etp`, `b30`, `restored`, `single30` giữ liên kết tới trace và sổ chi phí gốc. Chúng cần kho lưu trữ riêng. Với bản sao Git mới, dùng mục 1 để tái tính thống kê hoặc mục 2–3 để tạo dữ liệu mới.
