# LiteMAS v2 — kết quả kiểm kê ngoại tuyến

Bản ứng viên ngoại tuyến cho [thiết kế khóa luận](../../docs/LITEMAS_V2_HANDOFF_VI.md). Phạm vi gồm API-Bank và ToolSandbox. Chưa chạy pilot thật, chưa duyệt chi và chưa khóa bản chạy chính. [Hướng dẫn kỹ thuật](../../docs/LITEMAS_V2_OFFLINE_VI.md) ghi cách kiểm tra, phiên bản và các điểm còn phải chốt.

## Bảng hiện tại

[Ma trận 46 ô](matrix.csv) ghi số mẫu thiếu từng chỉ số, điều kiện sử dụng lại và nguồn dự toán. [Bảng kết quả](results.csv) chỉ đưa điểm đủ điều kiện, tỷ lệ ở thang 0–1. [Dữ liệu ghép cặp](paired_inputs.csv) giữ ID, nguồn, nhóm và mã băm. [Các phép so sánh định trước](contrasts.csv) tách từng họ RQ. Chưa kiểm định kết luận chính vì các họ so sánh chưa đủ ô.

| Giao thức | Phương pháp | Router | Chất lượng | USD chuẩn hóa / đơn vị | Giây hữu ích / đơn vị | Token / đơn vị |
|---|---|---|---|---:|---:|---:|
| API-Bank ETP | M3 | Nemotron | 182/242 | — | — | 16.512 |
| API-Bank ETP | M4 | Jev | 190/242 | 0,000864 | — | 21.213 |
| API-Bank ETP | M4 | Nemotron | 193/242 | — | — | 15.722 |
| ToolSandbox | Single | — | 47/73 · 0,7450 | — | — | — |
| ToolSandbox | M1 | Jev | 48/73 · 0,7619 | — | — | — |
| ToolSandbox | M1 | Nemotron | 50/73 · 0,7848 | — | — | — |
| ToolSandbox | M1 | Gemini Decisions | 48/73 · 0,7754 | — | — | — |
| API-Bank Strict | M2 | Jev | 253/447 | 0,000378 | — | 9.326 |
| API-Bank Strict | M4 | Jev | 267/447 | 0,000358 | — | 8.816 |
| API-Bank Strict | M4 | Nemotron | 250/447 | 0,000309 | — | 7.459 |

ToolSandbox hiển thị ETP rồi native similarity trung bình trên cùng 73 ID. M1 là Routing Only, M2 là Core, M3 thêm Progress và M4 thêm SR vào M3. DeepSeek ở cột router dùng bản 1214. Đừng so trực tiếp phần trăm Strict với ETP. Tập 242 và Strict đã được xem trong phát triển.

### Cơ sở giữ hoặc loại

- [API-Bank](api_evidence.json) gồm 1.452 trace ETP và 1.341 trace Strict khớp đầu vào, trạng thái, prompt, model, kết quả và mã băm. Đã chấm lại 1.341 dự đoán với checker native. ETP dùng kết luận hậu nghiệm đã có trên trace khóa. Kết quả phát lại chỉ xác nhận tính nhất quán, chưa chứng minh mọi nhãn đều đúng. Trong Strict, 59 lời gọi tham chiếu bị checker từ chối vẫn thuộc mẫu 447.
- Single dùng matched v1 trên test mới. Single 30 cũ đạt 141/242 với prompt khác. Fixed 158, M1 Jev 166 và M2 Jev 177 chỉ là đối chiếu lịch sử vì nhà cung cấp Qwen thay đổi trong cùng một lượt. Giữ bản chạy Flex nhất quán cho so sánh chính. A1 đổi backbone, B4 là Instruction, B6/B7 đổi prompt, B3 Strict nằm ngoài ma trận. Không nhập điểm từ các hàng này.
- [ToolSandbox](sandbox_evidence.json) gồm 438 cặp public/private đã tính cả bản cập nhật Maps Data3. DeepSeek 1017 khác 1214. Trong 73 test, Magentic-One cũ có 16 scenario và SkillOrchestra có 5 scenario ghi nhận hơn 7 tool thực thi ở một dispatch. Chạy lại cả hai hàng theo cap 7. Không chọn riêng các task thuận lợi. Điểm cũ 47 và 48 chỉ để tham khảo.
- [Sổ giá](reprice.json) ghép 2.067 trace với journal. Quy đổi theo [giá tham chiếu tạm](../../configs/litemas/v2.prices.json) từ usage và cost_details lưu cục bộ, có phân loại cache. Chưa xác minh giá hiện hành. Thiếu giá cho 3 lượt Together và 1 lượt ModelRun nên không xuất trung bình hai hàng có thiếu. Token đủ 2.067 đơn vị, USD đủ 2.063 đơn vị. Trace ToolSandbox cũ thiếu ID từng lượt worker. Không dùng tổng usage làm bằng chứng đã loại trùng. Không có hàng nào đủ dữ liệu retry để phục dựng latency hữu ích.
- Bảng mới phải sử dụng chất lượng và tài nguyên của cùng một lượt. Nếu chạy lại để đo thời gian, giữ kết quả mới kể cả khi giảm điểm. Không ghép giây từ lượt mới với điểm cũ.

## Dự trù OpenRouter

[Dữ liệu tính chi phí](budget.csv) và từng ô trong [ma trận](matrix.csv). Các số dưới đây tính bằng USD, đã cộng dự phòng 30% ở ba cột chi phí. Hai cột chính là hai lựa chọn thay thế. Pilot được cộng riêng một lần.

| Giao thức | Ô kế thừa | Còn thiếu chất lượng | Pilot | Chính chỉ bổ sung chất lượng | Chính đo đồng bộ |
|---|---:|---:|---:|---:|---:|
| API-Bank ETP | 3/19 | 3.872 episode | 11,98 | 32,57 | 33,26 |
| ToolSandbox | 4/19 | 1.095 scenario | 2,06 | 10,87 | 11,58 |
| Strict | 3/8 | 2.235 điểm | 0 | 1,57 | 2,17 |
| **Tổng tính trước khi làm tròn** | **10/46** | **4.967 episode và 2.235 điểm** | **14,04** | **45,00** | **47,02** |

Chi phí cơ sở chưa dự phòng lần lượt là 10,80, 34,62 và 36,17 USD. Nếu cần báo đủ latency cho khóa luận, chọn đo đồng bộ. Tổng dự trù gồm pilot là 61,06 USD. Nếu chỉ điền điểm còn thiếu thì dự trù 59,05 USD và để thiếu latency. Chênh lệch khoảng 2,01 USD. Không cộng hai phương án. Giá RapidAPI hoặc phí ngoài OpenRouter chưa xác minh, không giả định miễn phí. Số dư dự phòng 0,16 USD nằm ngoài ngân sách. Chưa truy vấn tài khoản.

Ước lượng dùng hóa đơn thí nghiệm cùng ô khi có, Single matched theo Train-100, các ô thiếu dùng proxy v1 theo số mẫu, M4 dựa trên Progress khi thiếu SR. Strict lấy quy mô từ hai hàng Jev và một hàng Nemotron, dự kiến riêng 0,25 USD cho Gemini và 0,28 USD cho DeepSeek mỗi 447 điểm. Các số này là giả định lập ngân sách. Độ bất định cao nhất nằm ở Magentic-One và SkillOrchestra API-Bank do chuyển ước lượng orchestrator từ ToolSandbox. Riêng hai hàng này dự kiến 14,75 USD trước dự phòng ở đợt chính. Cần cập nhật từ pilot.

Pilot dự kiến 1.820 episode API-Bank và 247 scenario ToolSandbox. 18 hàng API-Bank dùng Train-100, SkillOrchestra dùng 20 ID ngoài 80 ID học handbook. 19 hàng ToolSandbox dùng validation-13 cho đo kỹ thuật. Validation đã tham gia chọn handbook. Không dùng số đo pilot để báo điểm test. Strict chỉ kiểm tra ngoại tuyến. Chưa tính hai seed Random bổ sung hay benchmark thứ ba.
