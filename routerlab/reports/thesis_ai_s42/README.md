# Điều phối động với SLM trên API-Bank và ToolSandbox

**Kết quả chính của khóa luận, seed 42.** M4 Gemini Decisions đạt tỷ lệ hoàn thành quan sát cao nhất trên cả hai benchmark. Chưa đủ bằng chứng để xếp Gemini cao hơn các decision model khác về ETP khi so trong cùng workflow. Với cùng Jev, M1 và M4 vượt Single ở cả hai benchmark. Thêm SR vào M3 cho chênh lệch dương trên cả bốn cặp có dữ liệu, song các chênh lệch riêng chưa đạt ngưỡng thống kê sau hiệu chỉnh.

[Ma trận 48 ô](matrix.csv) · [110 kiểm định ghép cặp](contrasts.csv) · [Nhóm nhiệm vụ](groups.csv) · [Thẩm định ETP](AUDIT_VI.md) · [Hướng dẫn tái lập](REPRODUCE_VI.md)

## 1. Kết quả tổng hợp

M1 chỉ điều phối. M2 là LiteMAS Core với screening và review. M3 thêm Progress cho decision model. M4 thêm Structured Regeneration (SR) sau phản hồi yêu cầu sửa. A1 là đối chứng Core dùng expert và reviewer DeepSeek thay cho SLM. Bốn router trong bảng gồm Jev 1.14, Nemotron, Gemini Decisions và DeepSeek. Hai baseline Magentic-One và SkillOrchestra dùng LLM điều phối theo giao thức riêng.

ETP là kết quả chấm mù bằng AI sau phân xử. Mỗi ô hiển thị số đạt và tỷ lệ. Strict là độ chính xác dự đoán lời gọi tiếp theo trên lịch sử tham chiếu, được giữ riêng. Dấu — biểu thị ngoài ma trận chính.

| Phương pháp | Router | API-Bank ETP /242 | ToolSandbox ETP /73 | API-Bank Strict /447 |
|---|---|---:|---:|---:|
| Single | — | 141 · 58,26% † | 43 · 58,90% | — |
| Fixed | — | 157 · 64,88% † | 36 · 49,32% | — |
| Random | — | 167 · 69,01% | 27 · 36,99% | — |
| Magentic-One | — | 198 · 81,82% | 29 · 39,73% | — |
| SkillOrchestra | — | 160 · 66,12% | 40 · 54,79% | — |
| A1 · Core LLM | Jev | 189 · 78,10% | — | **283 · 63,31%** |
| M1 | Jev | 166 · 68,60% † | 53 · 72,60% | — |
| M1 | Nemotron | 168 · 69,42% | 52 · 71,23% | — |
| M1 | Gemini | 170 · 70,25% | 52 · 71,23% | — |
| M1 | DeepSeek | 165 · 68,18% | 50 · 68,49% | — |
| M2 | Jev | 178 · 73,55% † | 49 · 67,12% | 253 · 56,60% |
| M2 | Nemotron | 179 · 73,97% | 48 · 65,75% | 254 · 56,82% |
| M2 | Gemini | 182 · 75,21% | 51 · 69,86% | 258 · 57,72% |
| M2 | DeepSeek | 184 · 76,03% | 52 · 71,23% | 249 · 55,70% |
| M3 | Jev | 181 · 74,79% | 51 · 69,86% | — |
| M3 | Nemotron | 182 · 75,21% | 48 · 65,75% | — |
| M4 | Jev | 191 · 78,93% | 55 · 75,34% | 267 · 59,73% |
| M4 | Nemotron | 193 · 79,75% | 51 · 69,86% | 250 · 55,93% |
| M4 | Gemini | **203 · 83,88%** | **59 · 80,82%** | 275 · 61,52% |
| M4 | DeepSeek | 196 · 80,99% | 56 · 76,71% | 264 · 59,06% |

† Bốn ô API-Bank giữ điều kiện lịch sử theo quyết định nghiên cứu. Single 30 bước có khác biệt prompt. Fixed, M1 Jev và M2 Jev sử dụng nhiều nhà cung cấp Qwen. Chấm lại thống nhất cải thiện tính nhất quán của phép đo, song không xóa khác biệt khi thu trace. Tất cả 20 cấu hình ETP API-Bank đều được chấm lại. Hai kết quả [Strict bổ sung](strict_supplement.csv) từ nhánh API-Bank cũ gồm Magentic-One 273/447 và SkillOrchestra 51/447, giữ ngoài 48 ô đã định.

## 2. RQ1 · Khi nào điều phối động có lợi?

Đối chiếu theo cặp cùng ID với Jev làm router cố định. Mỗi giá trị là chênh lệch ETP theo điểm phần trăm, kèm p hai phía đã hiệu chỉnh Holm trên năm baseline của từng workflow.

| Đối chiếu | API-Bank | ToolSandbox |
|---|---:|---:|
| M1 − Single | +10,33 · p < 0,001 | +13,70 · p = 0,0318 |
| M2 − Single | +15,29 · p < 0,001 | +8,22 · p = 0,3248 |
| M3 − Single | +16,53 · p < 0,001 | +10,96 · p = 0,1086 |
| M4 − Single | +20,66 · p < 0,001 | +16,44 · p = 0,0164 |
| M4 − Fixed | +14,05 · p < 0,001 | +26,03 · p = 0,0015 |
| M4 − Random | +9,92 · p < 0,001 | +38,36 · p = 0,0015 |
| M4 − Magentic-One | −2,89 · p = 0,3713 | +35,62 · p = 0,0015 |
| M4 − SkillOrchestra | +12,81 · p = 0,0006 | +20,55 · p = 0,0164 |

Trên API-Bank, M4 Jev giải được 53 task Single trượt và bỏ lỡ 3 task Single đạt. Trên ToolSandbox các con số là 14 và 2. Tuy nhiên, Magentic-One có 198 task đạt trên API-Bank so với 191 của M4 Jev. Không thể kết luận LiteMAS luôn vượt mọi phương pháp điều phối động. Đối chiếu với hai baseline dùng LLM phản ánh khác biệt của cả hệ thống, gồm cơ chế điều phối, giao thức trao đổi và cách dùng công cụ.

## 3. RQ2 · Lựa chọn decision model theo chất lượng và chi phí

Gemini dẫn M1 trên API-Bank còn Jev dẫn M1 trên ToolSandbox. DeepSeek dẫn M2 ở cả hai. Gemini dẫn M4 ở cả hai. Trong các cặp router cùng workflow, p Holm nhỏ nhất về ETP là 0,1014 trên API-Bank và 0,2274 trên ToolSandbox. Thứ hạng chỉ có giá trị mô tả. Không có bằng chứng tương đương thống kê giữa các router.

| M4 | API-Bank đạt | USD / 242 | ToolSandbox đạt | USD / 73 | Giây / task ToolSandbox |
|---|---:|---:|---:|---:|---:|
| Jev | 191 | 0,20911 | 55 | 0,21866 | 25,66 |
| Nemotron | 193 | 0,15614 | 51 | 0,21123 | 24,80 |
| Gemini | 203 | 0,23448 | 59 | 0,29932 | 25,03 |
| DeepSeek | 196 | 0,08575 | 56 | 0,18748 | 26,42 |

DeepSeek M4 tiết kiệm khoảng 63% phí ghi nhận trên API-Bank và 37% trên ToolSandbox so với Gemini, với 7 và 3 task đạt ít hơn. Xem [phí ghép cặp API-Bank](../rq2_s42/pairs.csv) và [ToolSandbox](../ts_complete_s42/contrasts.csv). Phí có biên nhận không bao gồm học handbook, dịch vụ ngoài model hay chi phí chưa xác nhận. Cột observed_usd_total kế thừa [dữ liệu API-Bank đã công bố](bank_snapshot_9b866a2.csv) và bảng ToolSandbox. Đây là số theo giá thực tế từng đợt. Để trống các chỉ số không đo đủ, không điền 0. Thời gian M3 ToolSandbox thiếu hai lượt mỗi ô sau phục hồi.

**Điều kiện nhiệm vụ.** Trên 23 task hỗn hợp của API-Bank, M4 Gemini đạt 19, DeepSeek 15. Trên 115 task thay đổi trạng thái, DeepSeek đạt 99 và Gemini 98. Trên ToolSandbox, Gemini đạt 27/27 task thay đổi trạng thái, nhưng chỉ 6/14 task thiếu thông tin, còn DeepSeek đạt 7/14. Nhóm thiếu thông tin là điểm yếu chung, kể cả khi tỷ lệ hoàn thành toàn tập cao. Các nhóm nhỏ chỉ thích hợp để nêu giả thuyết. Không dùng tập test để học chính sách chọn router.

**Strict.** Trong M4, Gemini và Jev đều vượt Nemotron trên Strict với p Holm lần lượt 0,0030 và 0,0235. Điều này cho thấy kết luận phụ thuộc vào phép đo. Khả năng chọn đúng lời gọi tiếp theo trên lịch sử mẫu chỉ phản ánh một phần năng lực hoàn thành nhiệm vụ tự chủ.

## 4. RQ3 · Tách Progress và Structured Regeneration

Thắng/thua là số task chuyển trượt → đạt và đạt → trượt khi chuyển sang cấu hình bên phải. Chênh lệch tính bằng điểm phần trăm. Trong mỗi benchmark, tám cặp ETP thuộc chung một họ kiểm định.

| Thay đổi | Router | API-Bank thắng/thua | Δ · p Holm | ToolSandbox thắng/thua | Δ · p Holm |
|---|---|---:|---:|---:|---:|
| M2 → M3 | Jev | 19/16 | +1,24 · 1,000 | 7/5 | +2,74 · 1,000 |
| M2 → M3 | Nemotron | 16/13 | +1,24 · 1,000 | 6/6 | 0,00 · 1,000 |
| M3 → M4 | Jev | 15/5 | +4,13 · 0,1403 | 7/3 | +5,48 · 1,000 |
| M3 → M4 | Nemotron | 15/4 | +4,55 · 0,0961 | 9/6 | +4,11 · 1,000 |
| M2 → M4 | Jev | 23/10 | +5,37 · 0,1403 | 9/3 | +8,22 · 1,000 |
| M2 → M4 | Nemotron | 21/7 | +5,79 · 0,0752 | 4/1 | +4,11 · 1,000 |
| M2 → M4 | Gemini | 23/2 | +8,68 · 0,0002 | 9/1 | +10,96 · 0,5463 |
| M2 → M4 | DeepSeek | 15/3 | +4,96 · 0,0528 | 8/4 | +5,48 · 1,000 |

Progress có mức tăng ròng nhỏ và nhiều trường hợp đổi chiều. SR tăng ròng 10 và 11 task trên API-Bank, 4 và 3 trên ToolSandbox. Hướng tăng của SR giữ nguyên nếu dùng riêng từng bộ phiếu A hoặc B. Cả bốn đối chiếu M3 → M4 chưa đạt ngưỡng 0,05 sau hiệu chỉnh. Đây là bằng chứng mô tả về khả năng chuyển SR giữa hai môi trường gọi tool. Cần tránh suy rộng ra mọi miền hoặc quy toàn bộ mức tăng cho việc tuân thủ feedback.

Hiệu ứng gộp M2 → M4 với Gemini đạt ý nghĩa trên API-Bank. Gemini và DeepSeek thiếu M3 theo thiết kế, nên chưa tách được phần của từng khối. Với Strict, M2 → M4 tăng có ý nghĩa trên Jev, Gemini và DeepSeek, còn Nemotron giảm 4/447 điểm dự đoán và chưa có ý nghĩa.

**Đối chứng backbone.** A1 Jev dùng LLM đạt 189/242. M2 Jev dùng SLM đạt 178, M4 Jev đạt 191. Khoảng cách quan sát với A1 từ −11 thành +2 task. [So sánh thăm dò](backbone_exploratory.csv) M4 với A1 có p Holm 0,8804 và khoảng tin cậy 95% từ −4,55 đến +6,20 điểm. Chưa chứng minh M4 vượt hoặc tương đương LLM. Chỉ có A1 trên API-Bank.

## 5. Phạm vi suy luận

Đánh giá sử dụng một seed. ETP được thẩm định bằng AI. Các nhóm dùng công cụ trực tuyến có thể chịu ảnh hưởng thời điểm và nhà cung cấp. Đơn vị ghép là task trong từng benchmark. Dùng McNemar chính xác hai phía cho ETP API-Bank, hoán vị dấu theo 29 nhóm biến thể của ToolSandbox và 150 hội thoại của Strict. Khoảng tin cậy bootstrap 95% theo từng cặp, 10.000 lần lấy mẫu, seed 42. Hiệu chỉnh Holm riêng từng benchmark, giao thức và họ phép thử. Với RQ2, mỗi workflow là một họ. Với Strict, RQ3 có bốn cặp. Không cộng mẫu số giữa các benchmark hay coi hàng nghìn phiếu là các nhiệm vụ độc lập.
