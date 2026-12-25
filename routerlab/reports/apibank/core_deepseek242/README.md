# API-Bank 242 · So sánh backbone trong LiteMAS Core với Jev 1.14

**DeepSeek hoàn thành 188/242 nhiệm vụ, Qwen hoàn thành 177/242.** Mức tăng 4,55 điểm phần trăm chưa đạt ý nghĩa thống kê ở ngưỡng 5%. Phần chênh lệch chủ yếu đến từ các yêu cầu thay đổi trạng thái.

[Theo task](paired.csv) · [Tổng hợp](summary.json) · [Phân xử theo trace](review.json) · [Tập task](../../../manifests/apibank_etp_s42_242.json) · [Đợt Qwen](../README.md) · [Tiêu chí ETP](../../../docs/APIBANK_ETP_V1_VI.md)

## Điều kiện so sánh

Chạy mới một lần trên 242 đầu vào đã đối chiếu với trace Jev 1.14 của Qwen. Đặt cả ba vai trò proposer, binder và verifier thành DeepSeek V4.1 Flash 1214. Reviewer vẫn là DeepSeek V4.1 Flash 1214 ở cả hai nhánh, dùng lời gọi riêng. Jev thực hiện cả routing và screening. Dùng mode litemas của [framework v1](../../../docs/LITEMAS_FRAMEWORK_V1_VI.md), không thêm progress, masking hay module phục hồi. Giữ 10 hành động, 6 lượt sinh mỗi hành động và 30 lượt sinh toàn task gồm review. Mỗi lần quyết định tính phí riêng.

Qwen3.5-9B là đối chứng lịch sử với cùng đầu vào và quy trình Core tương thích. Hai cấu hình khác đợt chạy, provider và điều kiện tải có thể khác. Ở nhánh DeepSeek, expert và reviewer cùng checkpoint. Không suy rộng kết quả thành hiệu ứng kích thước model hoặc lợi thế chung của mọi LLM.

| Nhóm | DeepSeek | Qwen | Chênh lệch số task đạt |
|---|---:|---:|---:|
| Thay đổi trạng thái | 102/115 | 87/115 | +15 |
| Tra cứu | 78/104 | 83/104 | −5 |
| Hỗn hợp | 8/23 | 7/23 | +1 |
| Tổng | 188/242 (77,69%) | 177/242 (73,14%) | +11 |

| Cấp độ | DeepSeek | Qwen |
|---|---:|---:|
| L1 | 139/161 | 125/161 |
| L2 | 31/41 | 30/41 |
| L3 | 18/40 | 22/40 |

Hai cách chia trên dùng lại cùng task. Có 162 cặp cùng đạt, 39 cùng trượt, 26 chỉ DeepSeek đạt và 15 chỉ Qwen đạt. McNemar chính xác hai phía p = 0,1173. Khoảng tin cậy 95% của chênh lệch là [−2,09, +11,28] điểm phần trăm khi bootstrap ghép theo 73 nhóm family, 100.000 lần, seed 42. Đây là đối chiếu khám phá một cặp, không hiệu chỉnh cho các phân nhóm mô tả.

## Hành vi và chi phí

| Chỉ số | DeepSeek | Qwen lịch sử |
|---|---:|---:|
| Hành động gồm Finish | 897 | 953 |
| Lượt sinh gồm review | 2.388 | 3.159 |
| Quyết định routing / screening | 2.088 / 2.344 | 2.654 / 3.075 |
| ESCALATE / review thực gọi / REVISE | 50 / 44 / 22 | 90 / 84 / 77 |
| Lỗi cấu trúc / số task có lỗi cấu trúc | 179 / 52 | 305 / 116 |
| USD expert | 0,122032 | 0,321831 |
| USD reviewer | 0,003056 | 0,008858 |
| USD Jev routing | 0,116106 | 0,143851 |
| USD Jev screening | 0,131906 | 0,168897 |
| Tổng USD model theo trace | 0,373100 | 0,643437 |
| USD model / task đạt, tính cả chi phí thất bại | 0,001985 | 0,003635 |
| P50 / P95 giây mỗi task | 13,47 / 64,62 (n=240) | 34,10 / 100,73 (n=242) |

Lỗi cấu trúc gồm sai định dạng, công cụ không khả dụng và lỗi tham số theo schema. Riêng nhóm thay đổi trạng thái có 19 lỗi cấu trúc với DeepSeek và 168 với Qwen. Ở nhóm tra cứu hai số là 77 và 71, nhóm hỗn hợp là 83 và 66. Mô tả này giúp chọn nhóm lỗi cần kiểm tra trên validation. Chưa xác định quan hệ nhân quả giữa giảm lỗi và ETP.

USD là chi phí model theo trace của từng đợt, chưa quy đổi về cùng biểu giá, không gồm phí ngoài model. Trong đợt mới, 6.822 lần thử có 6.820 phản hồi mang ID duy nhất. Hai lần thử thiếu thông tin phí riêng. Số dư giảm 0,373100 USD sau khi cập nhật, khớp tổng trace khi làm tròn. Mức duyệt 0,80 USD. Hai task L1-309 và L1-310 gặp timeout dịch thuật, tiếp tục từ phản hồi model đã lưu rồi nhận kết quả dịch trực tiếp. Giữ cả hai task trong ETP và chi phí, loại khỏi thống kê thời gian do thiếu thời lượng liên tục. Không diễn giải so sánh thời gian lịch sử như thử nghiệm tốc độ có kiểm soát.

## Kiểm chứng ngoại tuyến

[Runner](../../../scripts/run_apibank_core_deepseek.py) · [Tiếp tục sau gián đoạn](../../../scripts/resume_apibank_core_deepseek.py) · [Kiểm tra](../../../scripts/audit_apibank_core_deepseek.py)

Đã xác minh đầu vào và mã băm nguồn, đối chiếu journal và checkpoint của từng phản hồi, kiểm tra không có progress, phát lại 242 episode bằng công cụ native và kết quả dịch vụ đã ghi. Bộ kiểm tra nhận diện 78 task có bằng chứng đạt tương ứng với trace đã duyệt và 30 task trượt theo điều kiện bắt buộc. AI phân xử 134 trường hợp còn lại theo yêu cầu, kết quả công cụ, hiệu ứng ghi và câu trả lời. Chưa có người chấm độc lập. Hai ca biên L3-115 và L3-116 được ghi trượt do mâu thuẫn kinh độ hoặc không lọc bán kính, xem lý do trong review.json. Không dùng nhãn để điều phối.

Từ routerlab có thể kiểm tra lại bằng lệnh dưới đây với kho trace cục bộ. Không cần gọi OpenRouter.

```powershell
$env:PYTHONUTF8 = '1'
$env:PYTHONPATH = 'src;scripts'
& runs/apibank/venv/Scripts/python.exe -B scripts/audit_apibank_core_deepseek.py --replay
```
