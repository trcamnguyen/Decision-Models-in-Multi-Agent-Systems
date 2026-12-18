# τ²-Bench Telecom · Pilot24, seed 42

> Bản lưu theo giai đoạn. Các đường dẫn trace nội bộ đã lược bỏ. Xem [báo cáo tổng hợp](TAU2_DEVELOPMENT_REPORT_VI.md) và [hướng dẫn bản công khai](TAU2_REPRODUCTION_VI.md).

Ngày 17/12/2026, cả ba cấu hình đã chạy đủ cùng 24 task. Evaluator native chấm đủ 72 episode. **JEV đạt 12/24, single đạt 7/24 và fixed đạt 3/24.** So với single, JEV giải được thêm 5 task tính theo chênh lệch ròng và tổng chi phí provider ghi nhận cao hơn khoảng 0,03 USD.

## Kết quả ghép cặp

| Cấu hình | Pass | Tỷ lệ | Worker | Caller | Router | Đổi role | Chi phí ghi nhận (USD) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Single | 7/24 | 29,2% | 721 | 693 | 0 | 0 | 0,8096 |
| Fixed | 3/24 | 12,5% | 1.197 | 1.111 | 0 | 1.173 | 1,7576 |
| JEV | 12/24 | 50,0% | 565 | 646 | 579 | 101 | 0,8396 |

| So sánh | Chỉ bên trái pass | Chỉ bên phải pass | Cùng pass | Cùng fail |
|---|---:|---:|---:|---:|
| JEV và Single | 8 | 3 | 4 | 9 |
| JEV và Fixed | 11 | 2 | 1 | 10 |
| Single và Fixed | 5 | 1 | 2 | 16 |

JEV cao hơn single 20,8 điểm phần trăm và cao hơn fixed 37,5 điểm phần trăm trên pilot. JEV dùng ít hơn single 156 lượt worker nhưng có thêm 579 lượt router. Chi phí riêng của router là 0,1029 USD. Tổng chi phí ghi nhận ở 72 checkpoint là **3,4068 USD**. Số này không bao gồm smoke và các lần gọi trong bản ghi hạ tầng đã được thay thế. Không dùng số này làm tổng tiền trên hóa đơn.

## Kết thúc hội thoại

| Cấu hình | Caller dừng | Agent dừng | Lỗi caller | Chạm 200 bước | Thời gian trung vị/episode |
|---|---:|---:|---:|---:|---:|
| Single | 15 | 0 | 7 | 2 | 91,8 giây |
| Fixed | 11 | 0 | 6 | 7 | 130,7 giây |
| JEV | 3 | 13 | 6 | 2 | 59,9 giây |

- Trong 19 episode có `user_error`, caller mô phỏng trả cả lời nhắn và tool trong một lượt. Evaluator τ² chấm 0 cho cả 19. Giữ nguyên các điểm này trong mẫu số. Không còn lỗi hạ tầng hoặc lỗi giao thức trước đánh giá ở 72 kết quả cuối.
- JEV chọn STOP 14 lần. Trong 13 episode được native ghi nhận `agent_stop`, 10 pass và 3 fail. Ở `telecom-046`, lượt STOP trùng giới hạn bước và native ghi nhận `max_steps`.
- Fixed đổi role sau mỗi lượt worker. Bảy episode fixed chạm trần bước, so với hai ở mỗi nhóm còn lại. Các nhóm chạy đồng thời với mức song song khác nhau, nên thời gian chỉ mang tính mô tả.

## Điều kiện và kiểm tra

Xem [thiết kế và hướng dẫn chạy](TELECOM_HARNESS_DESIGN_V1_VI.md). Dùng Telecom English text-v1, dual-control, Qwen3.5-9B qua OpenRouter cho worker và caller, JEV `typesafe/jev-1.13` cho dynamic. Mỗi task chạy một trial. Các nhóm có cùng ngân sách tương tác. Cả 24 task có ENV_ASSERTION và 4 task còn có ACTION. Pass yêu cầu reward chính thức bằng 1.

Sau hai smoke lỗi trộn lời nhắn và tool, cả ba cấu hình dùng `mixed_response: tool_only`. Khi model sinh đúng một tool hợp lệ kèm lời nhắn, adapter chỉ chuyển tool. Số lượt bỏ phần text là 73 ở single, 71 ở fixed và 64 ở JEV. Caller và evaluator giữ nguyên. Sau các lỗi HTTP 502 trong smoke, cả hai phía Qwen dùng `num_retries: 2` ở LiteLLM.

Trong pilot, `single/telecom-042` dừng trước đánh giá khi τ² giải mã JSON đối số tool. Harness phân loại lần đó là lỗi hạ tầng. Đã lưu riêng bản ghi lỗi trong `runs/telecom/infrastructure/` và resume đúng episode đó. Kết quả sau resume là 0. Không chạy lại các episode đã được chấm.

Đã đối chiếu reward với native simulation, ID với manifest, quyền gọi tool và thứ tự luân phiên của fixed. Ba protocol dùng chung mã SHA-256 `557c2be87d5fded5a5ae13f7112cbc0f1fca8f2694d94177f9f7f0eb548734d8` và τ² 2.0.0 tại `ac0d50e8897c12788a52b16cf57cc1d148715637`. So sánh JSON cục bộ nằm trong thư mục runs được Git bỏ qua.

Đây là pilot nội bộ với một trial mỗi task. Smoke dùng một task thuộc pilot để chỉnh harness. Pilot nằm trong full50 nên full50 không phải tập xác nhận độc lập. Lỗi caller và số lượng task nhỏ hạn chế khả năng suy rộng kết quả.
