# τ²-Bench · Từ Telecom đến Jev-LiteMAS

**Kiến trúc chung đã chọn** · [Jev-LiteMAS với chế độ `prerequisite`](TAU2_DECISION_MODELS_VI.md) dùng để so sánh các decision model. JEV là mốc tham chiếu. [V4](TAU2_V4_RESULTS_VI.md) tạm dừng sau Pilot54.

**Mốc hiện tại là [Global200](TAU2_GLOBAL200_RESULTS_VI.md).** Trên 200 cặp, Jev-LiteMAS `prerequisite` đạt **156/200 (78%)**, Global Single Dual đạt **142/200 (71%)**. Có 36 task chỉ Jev-LiteMAS đạt và 22 task chỉ Single đạt. Khoảng tin cậy bootstrap ghép cặp 95% cho chênh lệch là −0,5 đến +14 điểm phần trăm. McNemar hai phía cho p = 0,08695. Mức tăng quan sát được chưa đủ để kết luận ưu thế ở ngưỡng 5%.

## 1. Đổi caller trong Telecom

Giữ simulator và evaluator τ² tại commit `ac0d50e8897c12788a52b16cf57cc1d148715637`. Phần thay đổi là model đóng vai khách hàng, nhà cung cấp và cách orchestrator xử lý phản hồi kèm tool. Bốn đợt dưới đây dùng cùng [24 ID](../manifests/telecom_text_v1_pilot24_s42.json), seed 42, một trial mỗi cấu hình. Mỗi ô là số task đạt trên 24.

| Đợt | Caller | Kiểm tra giao tiếp | Single | Fixed | JEV |
|---|---|---|---:|---:|---:|
| [Ban đầu](TELECOM_PILOT24_RESULTS_VI.md) | Qwen3.5-9B | Bật | 7 | 3 | 12 |
| Flash | DeepSeek V4.1 Flash 1214 | Bật | 6 | 2 | 3 |
| Native | DeepSeek V4.1 Flash 1214 | Tắt | 18 | 9 | 19 |
| [Together](../configs/telecom/modal_jev.yaml) | Cùng DeepSeek, chỉ Together | Tắt | 24 | 14 | 22 |

Đợt đầu dùng worker Qwen3.5-9B qua OpenRouter và 200 bước. Ba đợt sau chuyển worker sang Modal và giới hạn 150 bước. Vì vậy không thể quy chênh lệch giữa hai đợt đầu cho riêng caller. Khi tắt `enforce_communication_protocol`, caller có thể kèm lời nhắn khi gọi tool. Worker vẫn dùng `tool_only`. Từ Native sang Together chỉ thay cấu hình provider của caller, cấm fallback. Đợt Together ghi nhận 1.516 phản hồi đúng provider và 0 lỗi trong 627 lần caller gọi tool.

**Official50 Telecom** ghép 24 task Together với 26 task còn lại. Enhanced Single đạt 50/50, JEV V1 đạt 46/50. Fixed chỉ có kết quả trên 24 task. Native Single dùng `LLMAgent` gốc cũng đạt 24/24 với Qwen3.5-9B, còn Qwen3.5-2B đạt 21/24. Cần phân biệt Native Single với Single có prompt RouterLab và với Global Single dùng cả ba miền.

Xem [harness Telecom](TELECOM_HARNESS_DESIGN_V1_VI.md). Các báo cáo cục bộ nằm trong `runs/telecom/`, gồm `modal_{flash,native,together}_pilot24_s42_VI.md`, `modal_together_official50_s42_VI.md` và `native_single/SLM_PILOT24_RESULTS_VI.md`.

## 2. Từ định tuyến đơn giản đến kiểm tra trước khi ghi

Trong Telecom, Fixed luân phiên bốn specialist. JEV V1 chọn một trong bốn specialist hoặc STOP theo từng lượt. Khi mở rộng sang Global, router phải suy ra miền từ hội thoại. Mốc định tuyến đơn giản (naive routing) trong bảng là Global V1. V2 Shared và các phiên bản sau thay đổi cả cách cung cấp bằng chứng hoặc phân quyền cho agent.

**Pilot54** gồm 15 Airline, 15 Retail và 24 Telecom. Cùng Qwen3.5-2B trên Modal, caller DeepSeek qua Together, giới hạn 150 bước, 10 lỗi, 900 giây. Chỉ Telecom có tool riêng phía caller. Các phiên bản đều dùng tập phát triển này.

| Phương pháp | Cơ chế | Pass trên 54 | Telecom trên 24 |
|---|---|---:|---:|
| [Global Single Dual](../src/routerlab/tau2_global.py) | Một agent thấy policy và 43 tool của ba miền | 40 | 23 |
| [V1](../src/routerlab/tau2_dynamic.py) | JEV chọn giữa 12 specialist hoặc STOP từ lời khách và sự kiện gần nhất | 39 | 17 |
| [V2 Shared](../src/routerlab/tau2_dynamic_v2.py) | Chia sẻ bằng chứng theo nguồn và đối tượng giữa specialist | 34 | 19 |
| [V3](../src/routerlab/tau2_dynamic_v3.py) | Mỗi miền có Executor, Analyst và Reviewer. Chỉ Executor nói với khách và dùng tool | 41 | 21 |
| [V3.1](../src/routerlab/tau2_dynamic_v31.py) | Mammoth thay JEV, nhận thêm lịch sử công khai và ngân sách còn lại | 43 | 24 |
| [V3.2](../src/routerlab/tau2_dynamic_v32.py) | Mammoth có thể cho thực thi, yêu cầu xem xét, thay hoặc bỏ bản nháp ghi | 40 | 23 |
| [Jev-LiteMAS Core](TAU2_JEV_LITEMAS_RESULTS_VI.md) | JEV chọn expert miền và sàng lọc lệnh ghi, Reviewer độc lập xem ca được chuyển | 37 | 20 |

[So sánh Pilot54](TAU2_GLOBAL_MAS_V31_V32_RESULTS_VI.md) dùng cùng ID cho từng phương pháp. V3.1 thay cả model và đầu vào router. Không thể tách riêng tác động của hai thay đổi này. [Thiết kế Telecom V2](TELECOM_MAS_V2_DESIGN_VI.md) là đề xuất cho một miền, cần phân biệt với [Global V2 Shared](TAU2_GLOBAL_MAS_V2_PLAN_VI.md) đã chạy.

## 3. Jev-LiteMAS đang dùng cơ chế nào?

1. [JEV](../src/routerlab/tau2_jev_litemas.py) chọn một trong ba Executor theo miền hoặc STOP. Expert thấy policy và tool của miền tương ứng.
2. Tra cứu và lời nhắn đi thẳng đến simulator. Với 19 loại tool ghi, JEV kiểm tra bản nháp trước khi thực thi. PASS cho phép gửi lệnh. ESCALATE chuyển bản nháp sang Reviewer DeepSeek độc lập.
3. Reviewer trả ACCEPT hoặc REVISE. Khi cần sửa, cùng expert nhận phản hồi riêng, tối đa hai lượt sửa trong một chuỗi. Bản nháp bị bác không vào môi trường. Các lượt xử lý riêng vẫn tiêu tốn ngân sách bước.
4. Chế độ `prerequisite` đặt phản hồi ở cuối đầu vào của expert và yêu cầu xử lý điều kiện đầu tiên còn thiếu, chẳng hạn tra cứu lại hoặc xin xác nhận. Phản hồi nội bộ không được tính là sự đồng ý của khách.

[Core](TAU2_JEV_LITEMAS_DESIGN_VI.md) mặc định là `original`. [Thử nghiệm chuyển feedback](TAU2_JEV_FEEDBACK_RESULTS_VI.md) ghi nhận lệnh cũ bị lặp ngay 52/59 lượt. Trên [13 task từng gọi Reviewer](TAU2_JEV_ACTION_RESULTS_VI.md), Core đạt 4/13, hai lần chạy `prerequisite` đều đạt 8/13, bằng Single. Đây là mẫu chọn theo hành vi Core. Không ghép 13 điểm mới vào Pilot54. [Runner Global200](../scripts/run_tau2_global200.py) chọn rõ `prerequisite`, giữ STOP, không bật bổ sung thông tin STOP hay review báo giá.

## 4. Đọc kết quả Global200

[Manifest tùy chỉnh](../manifests/tau2_global200_s42.json) loại các ID Pilot54 theo miền và cả Official50 Telecom. Tập này gồm 35 Airline, 85 Retail và 80 Telecom. Trong số 80 task Telecom có 71 ca MMS. Dùng Qwen3.5-2B BF16 trên [Modal L4](TAU2_QWEN_L4_VI.md). Caller và Reviewer dùng cùng model DeepSeek Flash qua Together, với ngữ cảnh tách biệt.

| Miền | Single | Jev-LiteMAS | Task có lỗi tool phía agent, Single → MAS |
|---|---:|---:|---:|
| Airline | 17/35 | 23/35 | 18 → 2 |
| Retail | 57/85 | 58/85 | 36 → 15 |
| Telecom | 68/80 | 75/80 | 10 → 22 |
| Tổng | 142/200 | 156/200 | 64 → 39 |

Jev-LiteMAS giảm 39% token phía hệ thống, nhưng chi phí API theo trace tăng từ 0,4185 lên 0,9338 USD, chưa tính GPU. Không task nào dùng hơn một expert miền. Vì vậy kết quả chưa tách được lợi ích của việc định tuyến lại mỗi lượt khỏi tác động của giới hạn tool theo miền và cơ chế review. Đối chứng còn thiếu là chọn miền một lần rồi giữ nguyên expert, bộ tool, Reviewer và ngân sách.

Nguồn đối chiếu gồm [200 cặp](TAU2_GLOBAL200_MATCHED.csv), [thống kê](TAU2_GLOBAL200_SUMMARY.json) và [phân tích trace, chi phí và giới hạn](TAU2_GLOBAL200_RESULTS_VI.md).

<a id="kiem-tra"></a>
## 5. Kiểm tra offline

Chạy `python -B routerlab/scripts/verify_tau2_published.py` từ thư mục gốc để kiểm tra các bảng Global200 và V4 bằng thư viện chuẩn Python. Lệnh này không chạy lại evaluator hay gọi API.

Để chạy test native trong PowerShell, dùng checkout đã ghim và môi trường Python của τ². Chạy riêng test Telecom trong môi trường RouterLab có pytest.

```powershell
$env:TAU2_ROOT = (Resolve-Path '..\tau2-bench').Path
$env:TAU2_DATA_DIR = Join-Path $env:TAU2_ROOT 'data'
$env:PYTHONPATH = (Resolve-Path routerlab/src).Path
$env:PYTHONUTF8 = '1'
$env:LITELLM_LOCAL_MODEL_COST_MAP = 'True'
$native = Join-Path $env:TAU2_ROOT '.venv\Scripts\python.exe'
& $native -B -m unittest discover -s routerlab/tests -p 'test_tau2*.py'
conda run -n routerlab python -B -m pytest routerlab/tests/test_telecom.py -q
```

Trong bản công khai, lệnh đầu dựng protocol từ checkout và manifest nếu không có archive. Nếu có `runs/tau2_global/jev-action-feedback-s42/protocol.json`, runner kiểm tra hash của lần chạy gốc. Lệnh thứ hai cần trace native cục bộ. Khi đủ 400 kết quả, runner báo `pending 0`. Audit đọc trajectory và ghi lại `summary.json` cùng `matched.csv` trong `runs/tau2_global/global200-l4-s42/`. Thư mục `runs/` được Git bỏ qua. Bản tổng hợp trong `docs/` có thể đọc độc lập.

```powershell
& $native -B routerlab/scripts/run_tau2_global200.py
& $native -B routerlab/scripts/audit_tau2_global200.py
```
