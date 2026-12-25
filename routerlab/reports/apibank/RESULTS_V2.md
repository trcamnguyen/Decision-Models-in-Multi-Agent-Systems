# API-Bank · Kết quả thực nghiệm

[Bảng chính CSV](thesis/API-Bank_Results.csv) · [CSV gồm cả hai cấu hình M3 bổ sung](results.csv) · [Thiết kế](../../docs/LITEMAS_V2_HANDOFF_VI.md) · [Kiểm tra ngoại tuyến](../../APIBANK_VI.md)

Có đủ 18 cấu hình ETP và 11 cấu hình Strict trong bảng chính. Mỗi ô ghi số mẫu đạt và tỷ lệ phần trăm. ETP đo khả năng hoàn thành nhiệm vụ tự chủ, còn chờ đánh giá mù độc lập. Strict dùng lịch sử tham chiếu để dự đoán lời gọi tiếp theo. Dấu — biểu thị ngoài phạm vi đo.

| Phương pháp | Bộ điều phối | ETP / 242 | Strict ACC / 447 | USD ETP | USD Strict |
|---|---|---:|---:|---:|---:|
| Single · 30 bước | — | 141 (58,26%) † | — | 0,05408 | — |
| Fixed | — | 158 (65,29%) † | — | 0,16921 | — |
| Random | Random | 167 (69,01%) | — | 0,10035 | — |
| Magentic-One | DeepSeek | 197 (81,40%) | 273 (61,07%) | 0,10786 | 0,12815 |
| SkillOrchestra | DeepSeek | 167 (69,01%) | 51 (11,41%) | 0,06418 | 0,03625 |
| A1 · LiteMAS Core (LLM) | Jev 1.14 | 188 (77,69%) | 283 (63,31%) | 0,37310 | 0,14668 |
| M1 · Routing Only | Jev 1.14 | 166 (68,60%) † | — | 0,49555 | — |
| M1 · Routing Only | Nemotron | 169 (69,83%) | — | 0,12465 | — |
| M1 · Routing Only | Gemini Decisions | 171 (70,66%) | — | 0,16569 | — |
| M1 · Routing Only | DeepSeek | 166 (68,60%) | — | 0,07790 | — |
| M2 · LiteMAS Core | Jev 1.14 | 177 (73,14%) † | 253 (56,60%) | 0,64344 | 0,16894 |
| M2 · LiteMAS Core | Nemotron | 181 (74,79%) | 254 (56,82%) | 0,13324 | 0,12245 |
| M2 · LiteMAS Core | Gemini Decisions | 184 (76,03%) | 258 (57,72%) | 0,19294 | 0,12086 |
| M2 · LiteMAS Core | DeepSeek | 184 (76,03%) | 249 (55,70%) | 0,07950 | 0,06130 |
| M4 · LiteMAS + Progress + SR | Jev 1.14 | 190 (78,51%) | 267 (59,73%) | 0,20911 | 0,16008 |
| M4 · LiteMAS + Progress + SR | Nemotron | 193 (79,75%) | 250 (55,93%) | 0,15614 | 0,13819 |
| M4 · LiteMAS + Progress + SR | Gemini Decisions | 202 (83,47%) | 275 (61,52%) | 0,23448 | 0,13414 |
| M4 · LiteMAS + Progress + SR | DeepSeek | 196 (80,99%) | 264 (59,06%) | 0,08575 | 0,05044 |

## Cách đọc kết quả

- A1 dùng Jev 1.14 cho routing và screening, DeepSeek V4.1 Flash 1214 cho expert và reviewer. M2 Jev dùng Qwen3.5-9B cho expert. Hai cấu hình chạy ở hai thời điểm khác nhau. Xem [đối chiếu backbone](core_deepseek242/README.md).
- Dấu † đánh dấu bốn ô ETP lịch sử được giữ lại. Single dùng prompt khác. Fixed, M1 Jev và M2 Jev dùng nhiều nhà cung cấp Qwen. Hai hàng M3 thăm dò chỉ có trong CSV mở rộng. Xem [kết quả lịch sử](README.md), [đối chiếu SR](jev_sr242/README.md) và [15 ô bổ sung cùng các ngoại lệ hạ tầng](v2_remaining/README.md).
- Hai baseline dùng DeepSeek V4.1 Flash 1214 điều phối trực tiếp và Qwen3.5-9B làm worker. So sánh theo toàn hệ thống vì mỗi baseline có quy trình điều phối riêng. Các con số mô tả lần chạy này. Chưa thể quy chênh lệch hoàn toàn cho router.
- USD là tổng phí model ghi nhận được cho từng cấu hình trên tập đánh giá, không gồm học handbook, dịch vụ ngoài model hay chi phí chưa xác nhận. Cột `observed_usd_total` khác với `usd` là phí chuẩn hóa trung bình. Ô trống thể hiện thiếu dữ liệu. Trong đợt 15 ô, chênh lệch chưa giải thích giữa biến động tài khoản và phí đã ghi không được phân bổ cho cấu hình.

## Hai baseline điều phối bằng LLM

- [Magentic-One](../../docs/APIBANK_MAGENTIC_CONTROL_VI.md) đạt [197/242 ETP](../../runs/apibank/controls_ds_v1/magentic_results/summary.json). Strict dùng [bước tổng hợp cuối của AutoGen](../../runs/apibank/magentic_strict447_v1/native_final/results/summary.json) khi dừng tự nhiên và giữ lệnh worker cuối khi hết lượt. Bản [chỉ lấy lệnh worker](../../runs/apibank/magentic_strict447_v1/results/summary.json) đạt 157/447. Chi phí 0,12815 USD đã bao gồm lượt worker. Thời gian Strict là tổng thời gian hoạt động của hai giai đoạn.
- [SkillOrchestra](../../docs/APIBANK_SKILLORCHESTRA_PLAN_VI.md) dùng 80 mẫu train để học và 20 để chọn [handbook 15 kỹ năng](../../runs/apibank/skillorchestra_ds_80_v1/select/book.json). Chi phí chuẩn bị riêng là 0,09618 USD. [Tổng kết](../../runs/apibank/skillorchestra_ds_80_v1/run_summary_242.json) đã tính [9 mẫu khôi phục](../../runs/apibank/skillorchestra_ds_80_v1/retry_9.csv) một lần. Hai lần gửi HTTP 502 thiếu phí. [Strict gốc](../../runs/apibank/skillorchestra_ds_80_v1/strict_results/summary.json) giữ nguyên đầu ra, đạt 51/447. Kết quả 264/447 khi thêm ngoặc vuông chỉ dùng để [chẩn đoán định dạng](../../runs/apibank/skillorchestra_ds_80_v1/format_diagnostic/summary.json).
