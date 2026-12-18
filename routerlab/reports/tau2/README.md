# Dữ liệu và báo cáo τ²-Bench

[Báo cáo tổng hợp](../../docs/TAU2_DEVELOPMENT_REPORT_VI.md) · [Hướng dẫn](../../docs/TAU2_REPRODUCTION_VI.md) · [Script tính lại](../../scripts/verify_tau2_report.py)

## Global Pilot54

| Tệp | Phạm vi và cách đọc |
|---|---|
| [pilot54.csv](pilot54.csv) | Một dòng mỗi ID. Các cột single, v1, v2, v3, v31, v32 và core có giá trị 1 khi đạt, 0 khi trượt. Ghép bảng Core với V3.2 theo ID, đối chiếu ba cột chung Single, V3.1 và V3.2. |
| [summary.json](summary.json) | Tổng hợp đợt kiểm tra Core gồm Single, V3.1, V3.2, Core, lỗi dịch vụ, các cặp khác điểm và phép đo bổ sung. |
| [single_modes.csv](single_modes.csv) | 54 ID × 3 chế độ. [Kết quả Single](single.md). |
| [v2_controls.csv](v2_controls.csv) | 54 dòng Shared. Chỉ 12 dòng wide=True có đối chứng Local và Union. Ô trống là chưa chạy. Xem [V1](v1.md), [V2](v2.md), [V3](v3.md) và [V3.1–V3.2](../../docs/TAU2_GLOBAL_MAS_V31_V32_RESULTS_VI.md). |
| [drafts.csv](drafts.csv) | 252 nháp Core theo thứ tự route trong từng task. proposal_group nhóm các lệnh cùng tên và đối số trong một task. at là vị trí lịch sử công khai. first_repair đánh dấu lần sửa trực tiếp đầu của mỗi tổ hợp ID, at và proposal_group. |
| [repair_audit.json](repair_audit.json) | Phân bố sửa trực tiếp theo task. [Kế hoạch khắc phục](../../docs/TAU2_JEV_LITEMAS_FEEDBACK_PLAN_VI.md). |
| [probe55.csv](probe55.csv) | 55 nháp lịch sử V3.2 được sàng lọc và review độc lập. tool_error là lỗi từ kết quả tool khi thực thi trong V3.2. |
| [order_check.json](order_check.json) | Phát lại thao tác Airline 041 để kiểm tra độ nhạy theo thứ tự. Không thay điểm gốc. [Kết quả Core](../../docs/TAU2_JEV_LITEMAS_RESULTS_VI.md). |

Trong bảng Pilot54, hậu tố `agent_errors` đếm lỗi tool phía assistant, `with_error` đánh dấu task có lỗi, `tools` đếm kết quả tool phía assistant. `service_tokens` cộng input và output của worker, router, screen và review. `api_usd` cộng router, screen, review, caller và judge trên trace có điểm, chưa tính GPU.

Trong bảng nháp, `same_actor`, `same_history` và `feedback_received` đối chiếu lượt tiếp theo. `next_action` phân biệt lặp nguyên lệnh, đổi lệnh ghi, đọc hoặc hỏi. `repair_tokens` tính token worker của lượt sửa. Ô trống biểu thị không áp dụng hoặc không còn lượt tiếp theo. Đơn vị thống kê chính là task. Nhiều nháp có thể thuộc cùng một vòng lặp.

## Telecom

- [Bảng Pilot24](telecom_pilot24.csv) gồm [đợt ban đầu](../../docs/TELECOM_PILOT24_RESULTS_VI.md), [Flash](modal_flash_pilot24.md), [native](modal_native_pilot24.md) và [Together](modal_together_pilot24.md).
- [Official50](telecom_official50.csv) ghép 24 task cũ với 26 task mới. [Kết quả](modal_together_official50.md).
- [Native Single](native_single.md), [so sánh backbone](slm.md) và [đổi caller](callers.md) có các bảng [backbone](telecom_backbones.csv) và [caller](telecom_callers.csv).

Tệp trích xuất giữ mã task benchmark, điểm và chỉ số cần thiết. Không kèm prompt, nội dung hội thoại, đối số tool, token xác thực hoặc raw response. Các tệp Markdown theo giai đoạn giữ nhận định tại thời điểm chạy. Dùng báo cáo tổng hợp để xem kết luận hiện tại.
