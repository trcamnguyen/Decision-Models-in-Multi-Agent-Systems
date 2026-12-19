# Global200 · Global Single Dual và Jev-LiteMAS trên τ²-Bench

**Jev-LiteMAS đạt 156/200 (78%), Global Single đạt 142/200 (71%).** Chênh lệch quan sát được là +7 điểm phần trăm. Trong 200 cặp, 120 cặp cùng đạt, 22 cùng trượt, 36 chỉ MAS đạt và 22 chỉ Single đạt. McNemar chính xác hai phía p = 0,08695. Khoảng tin cậy bootstrap ghép cặp 95% cho chênh lệch là −0,5 đến +14 điểm phần trăm. Với ngưỡng 5%, chưa đủ bằng chứng để khẳng định MAS có accuracy cao hơn.

[Danh sách task](../manifests/tau2_global200_s42.json) · [Kết quả từng cặp](TAU2_GLOBAL200_MATCHED.csv) · [Tổng hợp và kiểm định](TAU2_GLOBAL200_SUMMARY.json) · [Runner](../scripts/run_tau2_global200.py) · [Kiểm tra offline](../scripts/audit_tau2_global200.py)

## Thiết kế

- Dùng 35 Airline, 85 Retail, 80 Telecom. Đây là tập tùy chỉnh. Loại 15 Airline và 15 Retail của Pilot54, cùng toàn bộ Official50 Telecom đã chạy, bao gồm 24 Telecom pilot. Chọn theo thứ tự SHA-256 của `42|domain|canonical_task_id` từ danh sách base cho Airline, Retail và full cho Telecom. Không dùng kết quả chấm để chọn task. Không có ID trùng Pilot54 trong cùng miền. Vẫn có thể trùng mẫu nghiệp vụ hoặc biến thể. Trong 80 Telecom có 71 ca MMS và 9 ca dữ liệu di động.
- Simulator native tại revision `ac0d50e8897c12788a52b16cf57cc1d148715637`, tiếng Anh, dual control, seed 42, một trial mỗi task và phương pháp. Giới hạn 150 bước, 10 lỗi, 900 giây. Chấm theo evaluator gốc. Hội thoại sinh độc lập nên cùng seed không bảo đảm cùng diễn biến.
- Cùng Qwen3.5-2B BF16 trên một L4. Caller và reviewer dùng DeepSeek V4.1 Flash 1214 qua Together. Giữ Global Single Dual đóng băng. Chọn Jev-LiteMAS `prerequisite` từ trước khi chạy, JEV giữ quyền STOP. Không bật biến thể bổ sung thông tin STOP và không bật review báo giá. Tối đa 8 episode chạy song song, thứ tự trong cặp được xáo với seed 42.
- Kiểm tra 400 file kết quả, 400 trajectory, canonical ID, seed, model, provider, thao tác ghi và feedback. Mỗi ID có đúng một kết quả mỗi bên. Các chỉ số nhị phân dùng McNemar chính xác hai phía. Bootstrap lấy lại 200 cặp có hoàn lại 5.000 lần với seed 42. Giả thiết cặp độc lập có giới hạn khi nhiều ID cùng mẫu đề. Các phân tích theo miền và chỉ số phụ mang tính thăm dò, chưa hiệu chỉnh đa kiểm định.

## Kết quả theo miền

| Miền | Single đạt | MAS đạt | Chỉ MAS đạt | Chỉ Single đạt | Task có lỗi tool Single → MAS |
|---|---:|---:|---:|---:|---:|
| Airline | 17/35 | 23/35 | 10 | 4 | 18 → 2 |
| Retail | 57/85 | 58/85 | 16 | 15 | 36 → 15 |
| Telecom | 68/80 | 75/80 | 10 | 3 | 10 → 22 |
| Tổng | 142/200 | 156/200 | 36 | 22 | 64 → 39 |

Airline và Telecom đóng góp 13 trong 14 task tăng ròng. Retail chỉ tăng một task dù hai phương pháp khác kết quả ở 31 ID. Trong Telecom, số lần kiểm tra MMS cuối cùng thành công tăng từ 59/71 lên 66/71. Đồng thời, số lỗi tool tăng từ 21/487 lên 30/622 và số task đạt không có lỗi tool giảm từ 64 xuống 56.

## Độ tin cậy và hiệu quả

| Chỉ số trên 200 task | Single | Jev-LiteMAS |
|---|---:|---:|
| Đạt, không gặp lỗi tool phía agent | 117 | 127 |
| Có ít nhất một lỗi tool phía agent | 64 | 39 |
| Có ít nhất hai lần gọi tool liên tiếp gặp lỗi | 33 | 6 |
| Lỗi tool / tổng tool calls phía agent | 221/1.631 | 55/1.558 |
| Gọi sai miền | 114 | 6 |
| Lỗi sau khi trừ sai miền | 107 | 49 |
| Dừng do quá nhiều lỗi | 11 | 0 |
| Dừng do hết bước | 6 | 4 |
| Hết thời gian | 0 | 1 |
| Token Qwen | 81.877.806 | 35.086.503 |
| Token phía hệ thống, gồm cả điều phối và review | 81.877.806 | 49.949.920 |
| Lượt gọi model phía hệ thống | 4.038 | 8.149 |
| Trung vị thời gian native mỗi episode | 141,33 giây | 132,30 giây |
| Trung bình thời gian native mỗi episode | 167,58 giây | 162,02 giây |
| API theo trace đã chấm, gồm caller và evaluator, chưa tính GPU | 0,41850 USD | 0,93378 USD |

- Số task có lỗi tool giảm 12,5 điểm phần trăm, p = 0,00587. Số task có chuỗi lỗi giảm 13,5 điểm phần trăm, p = 0,0000143. Hai lỗi liên tiếp tính theo thứ tự các lần gọi tool phía agent, có thể có hội thoại xen giữa. Tool không báo lỗi vẫn có thể thực hiện sai nghiệp vụ.
- Task đạt không lỗi tool tăng 5 điểm phần trăm, p = 0,320. Trên 120 task cùng đạt, Single có 100 task sạch lỗi và MAS có 97. Số lỗi tương ứng là 51 và 30. Mức giảm lỗi tập trung ở một số task có nhiều lỗi.
- MAS giảm 39,0% token phía hệ thống và dùng ít token hơn ở 187/200 cặp. Mỗi cặp giảm trung bình 159.639 token, khoảng tin cậy 95% từ 131.563 đến 186.569. API theo trace tăng khoảng 2,23 lần. Không cộng token caller và evaluator vào token phía hệ thống.
- Chênh lệch thời gian trung bình MAS trừ Single là −5,56 giây, khoảng tin cậy 95% từ −18,75 đến +8,76 giây. Trên 120 task cùng đạt, trung bình MAS mất 155,30 giây so với Single 148,89 giây. Chưa có bằng chứng tăng tốc ổn định. Các episode dùng chung GPU và có thời gian chờ dịch vụ.

## Cơ chế và trace

JEV ra 3.929 quyết định định tuyến, sàng lọc 285 đề xuất ghi, gọi reviewer 88 lần trên 56 task. Có 66 yêu cầu sửa trên 43 task. Có 65 lượt chuyển feedback đến cùng expert và 5 lần lặp y nguyên lệnh ngay sau đó. Telecom 2159 hết bước trước khi xử lý phản hồi cuối. Trong 36 task MAS thắng, 10 task nhận yêu cầu sửa. Không thể quy toàn bộ mức tăng cho reviewer.

- **Retail 054**. Reviewer phát hiện đề xuất hoàn tiền về thẻ khác với thẻ gốc. Expert giải thích chính sách, khách xác nhận thẻ gốc và lệnh hoàn sau đó dùng đúng thẻ. Single chuyển nhân viên, trong đó hai lần gọi nhầm miền.
- **Airline 043**. Reviewer yêu cầu lấy xác nhận trước khi hủy. Expert trình bày lại chi tiết, khách xác nhận và expert mới gọi tool. MAS đạt. Single gọi bốn lệnh hủy và trượt.
- **Airline 027**. Single liên tục gọi công cụ Telecom. MAS dùng công cụ Airline và đạt mà không cần yêu cầu sửa. Trong toàn bộ 24 task Single từng gọi sai miền, 13 task chỉ MAS đạt, 9 cả hai đạt và 2 cả hai trượt. Đây là phân tích sau khi quan sát, chưa đủ để quy nguyên nhân.
- **Retail 063 và 064**. Khách mở đầu bằng câu hỏi về thơ. Cả hai lần JEV chọn STOP ngay khi nhận câu đầu, trước khi bất kỳ expert nào được gọi. Single đạt cả hai. Đây là hai trường hợp có thể quy quyết định dừng trực tiếp cho router.
- **Telecom 2068**. Sau khi reviewer phản đối bật roaming, expert kiểm tra lại đường dây rồi JEV dừng sau kết quả tool. MAS trượt và Single đạt. **Telecom 2034** cho thấy reviewer cũng có thể phản đối nhiều lần trước khi lệnh bật roaming cuối cùng được thực hiện và khách kiểm tra MMS thành công.

Không có task nào dùng hơn một expert miền. Kết quả ủng hộ nghiên cứu tiếp kiến trúc gồm chuyên môn hóa, kiểm tra đề xuất và feedback. Chưa tách được giá trị của định tuyến lại sau từng bước. Đối chứng phù hợp tiếp theo là chọn miền một lần và giữ cùng bộ tool, reviewer, feedback và ngân sách.

## Sự cố và độ nhạy

Có 10 lần chạy không có điểm do lỗi 429 hoặc 500, gồm 7 Single và 3 MAS. Chỉ chạy lại phần thiếu điểm. Có 17 sự kiện thử lại trong lớp gọi model của MAS, đây không phải trial mới. Sau đợt đầu đã có 374 điểm, đợt tiếp theo chỉ chạy 26 episode còn thiếu.

Airline 038 của MAS nhận điểm 0 native do timeout sau khoảng 902 giây trong lúc dịch vụ gián đoạn. Single đạt. Giữ cặp này trong kết quả chính. Khi loại riêng cặp này, MAS đạt 156/199, Single 141/199, số cặp thắng và thua là 36 và 21, p = 0,06274. Kết luận theo ngưỡng 5% không đổi.

## Chi phí và đối soát

Hai đợt worker ghi nhận tổng cộng khoảng 9.594 giây, tương đương 2 giờ 40 phút, gồm khởi động và gián đoạn. Sau khi L4 tự thu hồi, Modal báo 0 task, mức sử dụng credit toàn workspace tăng 2,70 USD và phí ngoài credit là 0 USD. Vì hai bên chia sẻ GPU, chưa tách chi phí GPU theo từng phương pháp.

API theo 400 trace đã chấm là 1,35228 USD. Trong thời gian theo dõi, số dư toàn tài khoản OpenRouter giảm 2,26295 USD. Phần chênh 0,91067 USD chưa phân bổ được từ các trace đã chấm. Không cộng hai số này với nhau và không quy toàn bộ chênh lệch cho retry. Các số tài khoản có thể gồm hoạt động khác và độ trễ cập nhật.

Có thể chạy lại kiểm tra offline bằng `python -B routerlab/scripts/audit_tau2_global200.py` trên máy có thư mục trace gốc. Dữ liệu trong CSV dùng tiền tố `single_` và `prerequisite_`. Chỉ số `with_error` thể hiện task có bất kỳ lỗi tool nào phía agent, `chain` biểu thị có lỗi ở hai lần gọi tool liền nhau, `clean_pass` yêu cầu vừa đạt điểm vừa không có lỗi tool.
