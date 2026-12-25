# RQ2 · Ảnh hưởng của decision model trong cùng workflow

**Gemini Decisions có ETP quan sát cao nhất ở M4 trên cả hai benchmark.** Khi ghép cặp từng task và hiệu chỉnh Holm, dữ liệu chưa đủ để khẳng định một router vượt các router khác về ETP. Trong Strict M4, Gemini Decisions và Jev đều vượt Nemotron. DeepSeek dùng ít tiền hơn Gemini ở cả hai hàng M4 tự chủ có thể đối chiếu chi phí. Cần phân biệt lựa chọn theo tỷ lệ hoàn thành và lựa chọn theo chi phí.

[Ma trận 48 ô](matrix.csv) · [32 cấu hình RQ2](models.csv) · [Kết quả theo nhóm](groups.csv) · [So sánh ghép cặp](pairs.csv) · [Dữ liệu từng đơn vị](units.csv) · [SkillOrchestra trên API-Bank](SKILL_BANK_VI.md)

## Kết quả chính

Mỗi ô là số đạt và phần trăm. M1 chỉ routing, M2 LiteMAS Core, M3 thêm Progress, M4 thêm Progress và Structured Regeneration. M3 chỉ có hai router theo thiết kế. A1 dùng backbone khác nên để trong ma trận đối chứng. DeepSeek ở đây là LLM tổng quát thực hiện quyết định bằng JSON, ba router kia dùng giao diện Decisions. Không tách được ảnh hưởng của giao diện khỏi checkpoint.

| Benchmark và chỉ số | Workflow | Jev 1.14 | Nemotron | Gemini Decisions | DeepSeek |
|---|---|---:|---:|---:|---:|
| API-Bank ETP /242 | M1 | 166 · 68,60% † | 169 · 69,83% | **171 · 70,66%** | 166 · 68,60% |
| | M2 | 177 · 73,14% † | 181 · 74,79% | **184 · 76,03%** | **184 · 76,03%** |
| | M3 | 180 · 74,38% | **182 · 75,21%** | — | — |
| | M4 | 190 · 78,51% | 193 · 79,75% | **202 · 83,47%** | 196 · 80,99% |
| API-Bank Strict /447 | M2 | 253 · 56,60% | 254 · 56,82% | **258 · 57,72%** | 249 · 55,70% |
| | M4 | 267 · 59,73% | 250 · 55,93% | **275 · 61,52%** | 264 · 59,06% |
| ToolSandbox ETP /73 | M1 | Bị chặn | 51 · 69,86% | Bị chặn | **52 · 71,23%** |
| | M2 | 49 · 67,12% | 49 · 67,12% | **54 · 73,97%** | 53 · 72,60% |
| | M4 | 56 · 76,71% | 52 · 71,23% | **59 · 80,82%** | 57 · 78,08% |

† Hai ô Jev dùng nhiều provider Qwen. Xem riêng các cặp này như kết quả lịch sử. Single và Fixed trên API-Bank cũng có ngoại lệ đã ghi ở [bảng nguồn](../apibank/RESULTS_V2.md). Các đợt khác thời điểm, seed 42, có công cụ trả dữ liệu theo thời gian. ETP là điểm sơ bộ, cần hai người chấm độc lập và phân xử trước khi chốt. Strict dùng lịch sử tham chiếu. Không cộng các mẫu số hay lấy trung bình giữa hai benchmark.

## Kiểm định ghép cặp

Đối chiếu ID, nguồn, đầu vào API-Bank và SHA-256 trace trước khi tính. Có 7.694 quan sát theo cấu hình, gồm 3.388 episode API-Bank, 3.576 điểm Strict và 730 episode ToolSandbox. Đó là các phép đo lặp trên cùng tập nhiệm vụ. Áp dụng [quy tắc RQ2](../../docs/LITEMAS_V2_HANDOFF_VI.md) và [phân tích v2](../../src/routerlab/litemas_v2/analysis.py).

- API-Bank ETP dùng McNemar chính xác hai phía với 242 nguồn riêng. Strict dùng hoán vị dấu chung cho mọi điểm trong một hội thoại, 150 hội thoại. ToolSandbox dùng 29 cụm biến thể theo [quy tắc kịch bản](../../scripts/report_toolsandbox_grouped_inference.py), giữ trọng số từng task. Các phép so sánh liên tục dùng hoán vị ghép cặp.
- Bootstrap ghép cặp và hoán vị 10.000 lần, seed 42. Holm theo từng giao thức × workflow × metric. Giữ sáu phép thử dự kiến cho bốn router kể cả khi thiếu cặp, riêng M3 một phép thử. Khoảng tin cậy 95% từng cặp chưa điều chỉnh đa so sánh. Kết luận ý nghĩa ở mức 5% dựa trên p đã hiệu chỉnh.
- [pairs.csv](pairs.csv) có 44 so sánh chất lượng và 93 so sánh tài nguyên hoặc similarity. Chênh lệch là cột phải trừ cột trái. Wins đếm đơn vị có giá trị bên phải cao hơn, với chi phí và thời gian giá trị thấp hơn có lợi. Chỉ tính từng cặp khi đủ toàn bộ mẫu cho metric đó.

| Chỉ số | So sánh | Thắng / thua / hòa của model trước | Δ điểm % | Khoảng 95% | p Holm |
|---|---|---:|---:|---:|---:|
| API-Bank ETP M4 | Gemini so với Jev | 17 / 5 / 220 | +4,96 | +1,24 đến +8,68 | 0,1014 |
| API-Bank ETP M4 | Gemini so với DeepSeek | 10 / 4 / 228 | +2,48 | −0,41 đến +5,37 | 0,7183 |
| Strict M4 | Gemini so với Nemotron | 30 / 5 / 412 | +5,59 | +2,98 đến +8,19 | **0,0030** |
| Strict M4 | Jev so với Nemotron | 22 / 5 / 420 | +3,80 | +1,50 đến +6,13 | **0,0235** |
| ToolSandbox M4 | Gemini so với Nemotron | 8 / 1 / 64 | +9,59 | +1,56 đến +17,14 | 0,3828 |
| ToolSandbox M1 | DeepSeek so với Nemotron | 5 / 4 / 64 | +1,37 | −6,58 đến +12,86 | 1,0000 |

Kết quả không có ý nghĩa thống kê chưa chứng minh tương đương. Đặc biệt, 73 biến thể ToolSandbox chỉ cho 29 cụm. Các so sánh theo nhóm dưới đây mang tính mô tả.

## Khi nào từng router có lợi thế quan sát được?

| M4 | Jev | Nemotron | Gemini | DeepSeek |
|---|---:|---:|---:|---:|
| API-Bank tra cứu /104 | 81 | 82 | **85** | 80 |
| API-Bank thay đổi trạng thái /115 | 93 | 95 | 98 | **100** |
| API-Bank hỗn hợp /23 | 16 | 16 | **19** | 16 |
| ToolSandbox tra cứu /32 | 25 | 24 | **26** | 24 |
| ToolSandbox thay đổi trạng thái /27 | 25 | 25 | **27** | 26 |
| ToolSandbox thiếu thông tin /14 | 6 | 3 | 6 | **7** |

Gemini hơn DeepSeek 6 task API-Bank, gồm +5 tra cứu, +3 hỗn hợp và −2 thay đổi trạng thái. Trên ToolSandbox chênh 2 task, gồm +2 tra cứu, +1 thay đổi trạng thái và −1 thiếu thông tin. Jev đạt 19/40 ở Level 3 API-Bank, bằng Gemini. Kết quả không ủng hộ chọn một router cố định cho mọi loại nhiệm vụ chỉ từ thứ hạng tổng.

## Hành vi trong trace M4

- API-Bank L1-065 yêu cầu kiểm tra lịch họp. Sau các lệnh sai, Gemini yêu cầu review. Reviewer chỉ ra QueryMeeting đã hiện diện, expert sửa, thực thi truy vấn và báo đúng cuộc họp. DeepSeek kết thúc sau các lệnh sai lặp lại. Trên cả tập, Gemini yêu cầu review 358/1.235 lần SCREEN, DeepSeek 225/1.216. DeepSeek ghi 0 lần đổi giữa 974 chuyển tiếp expert, Gemini 125/993. Một trường hợp điển hình chỉ minh họa cơ chế.
- ToolSandbox thêm liên hệ ở task đầu. Với Nemotron, worker yêu cầu cùng thao tác ghi 7 lần. Sáu lần dùng lại kết quả đã có nên chỉ tạo một liên hệ. Jev yêu cầu sửa khi reviewer nhận ra nguy cơ trùng. Cả hai đều đạt ETP. Tách lần lặp khỏi thay đổi thực tế tránh suy diễn thành sáu lần ghi sai.
- Trên ToolSandbox, Nemotron yêu cầu review 13/577 lần SCREEN, Gemini 113/515, Jev 163/566 và DeepSeek 140/443. Sau loại các lần trả lại kết quả từ bộ nhớ đệm, số cặp hành động liên tiếp trùng nhau lần lượt là 74/246, 10/159, 9/156 và 7/130. Tỷ lệ hoàn thành trong nhóm có lỗi tương ứng 17/26, 18/24, 20/26 và 19/25. Các router không gặp lỗi ở cùng một tập con, nên đây không phải ước lượng nhân quả của review.

Trong [models.csv](models.csv), các cột num và den lưu tử số và mẫu số. Chuyển expert được đếm trên chuỗi lần sinh của expert trên API-Bank hoặc các dispatch có executor trên ToolSandbox. STOP tính trên ROUTE, ESCALATE trên SCREEN, REVISE trên review. Recovery tính khi gặp lỗi thực thi và cuối cùng đạt ETP. Strict không thực thi tool. Đếm lặp theo tên và đối số nghiệp vụ, bỏ Finish, giữ lỗi. Có cột riêng gồm cả cache. STOP của API-Bank duyệt hành động hiện tại, nên tránh so trực tiếp tần suất với STOP của ToolSandbox.

## Tài nguyên

| ToolSandbox | Router | USD đã ghi nhận /73 | Giây hữu ích TB | Token TB | Native similarity TB |
|---|---|---:|---:|---:|---:|
| M1 | Nemotron | 0,1458 | 16,61 | 24.265 | 0,7483 |
| M1 | DeepSeek | 0,1638 | 19,34 | 23.562 | 0,7416 |
| M2 | Jev | 0,1822 | 21,71 | 44.830 | 0,8115 |
| M2 | Nemotron | 0,1992 | 25,32 | 47.883 | 0,7795 |
| M2 | Gemini | 0,2501 | 20,40 | 36.901 | 0,8721 |
| M2 | DeepSeek | 0,1921 | 27,07 | 37.886 | 0,8719 |
| M4 | Jev | 0,2187 | 25,66 | 54.779 | 0,8662 |
| M4 | Nemotron | 0,2112 | 24,80 | 50.730 | 0,7824 |
| M4 | Gemini | 0,2993 | 25,03 | 43.881 | 0,8590 |
| M4 | DeepSeek | 0,1875 | 26,42 | 38.218 | 0,8749 |

Ở M4, DeepSeek có phí ghi nhận thấp hơn Gemini khoảng 37% trên ToolSandbox và 63% trên API-Bank ETP (0,08575 so với 0,23448 USD). Cả hai chênh lệch phí có p Holm dưới 0,001. Trên ToolSandbox M4, DeepSeek đứng đầu similarity còn Gemini đứng đầu ETP. Chênh similarity và thời gian giữa hai cấu hình chưa đạt ngưỡng. Nếu ưu tiên ngân sách, DeepSeek là lựa chọn đáng cân nhắc. Chưa đủ dữ liệu đồng nhất để xếp hạng phí cả bốn router trên API-Bank.

USD đã ghi nhận gồm simulator trên ToolSandbox. Cột paid_usd trong models.csv là trung bình trên mỗi đơn vị, paid_usd_total trong matrix.csv là tổng. Cột usd dùng giá chuẩn hóa riêng. Các cột n cho biết độ phủ. Để trống nếu thiếu mẫu, không thay giá thiếu bằng 0. Latency hữu ích dựa trên ledger v2. Những ô API-Bank có phục hồi thiếu thời gian đầy đủ, ví dụ Gemini M4 chỉ có 240/242. Chi phí lịch sử dùng usage của trace cuối, không phân bổ số dư chưa giải thích ở [đợt trước](../apibank/v2_remaining/README.md).

## Bất nhất cần thẩm định

Ở L3-115, tool trả kinh độ dương cho kết quả A và C trong khi truy vấn New York có kinh độ âm. M4 Gemini và DeepSeek cùng trả A và C. Gemini được kế thừa nhãn đạt từ câu trả lời trước, DeepSeek bị loại vì mâu thuẫn tọa độ. Cần chấm lại ẩn danh cùng rubric cho mọi cấu hình. Giữ nguyên nhãn sơ bộ và mẫu số 242.

[Kiểm tra độ nhạy hậu nghiệm](sensitivity.csv) bỏ cùng một ID ở mọi router cho thấy thứ hạng M4 không đổi, Gemini hơn DeepSeek 5 thay vì 6 task. Nếu bỏ cả nhóm NearbyRestaurants L3-115 đến L3-119, Gemini so với Jev đạt p Holm 0,0432 thay vì 0,1014. Sự phụ thuộc vào lựa chọn mẫu là lý do giữ nguyên phép thử trên 242 làm kết luận chính. Không dùng tập 237 để tuyên bố ý nghĩa thống kê.

## Đợt bổ sung M1 và tái lập

Đã khóa [292 vị trí M1](../../configs/litemas/ts_m1_rq2_s42.json) theo thiết kế ts-review-1. Bảo toàn prompt, adapter hội thoại, trần 12 dispatch, 16 tool, 7 tool mỗi dispatch, 4 lượt simulator, 600 giây. Không dùng reviewer, Progress hoặc SR. Bốn yêu cầu alpha đầu bị từ chối trước khi nhận quyết định. Đổi đường dẫn theo [hướng dẫn Decisions v1](https://openrouter.ai/blog/announcements/decisions-api-v1/), giữ payload. Jev và Gemini tiếp tục bị HTTP 403 vì giới hạn khu vực. Tách hàng đợi, giảm từ 8 xuống 6 process cho phần còn lại, không thay checkpoint. Có 8 episode bị từ chối ngay, 138 chưa khởi động, 146 đã hoàn tất. Không chấm lỗi truy cập thành trượt. [Phụ lục M1 cũ](historical_m1_only.csv) dùng cùng adapter cũ cho bốn router, điểm lần lượt 48, 50, 48, 49 theo thứ tự bảng. Không ghép với M1 mới.

Đã kiểm tra [1.695 phản hồi thành công và 12 yêu cầu 403](m1/billing.csv). Tổng phí OpenRouter 0,30953176812 USD, trần 0,94 USD. Số dư từ 2,963721213 xuống 2,654189650 USD. Không định giá ngoài OpenRouter. [Kết quả M1](m1/partial_episodes.csv) dùng tiền tố partial vì mới đủ 2/4 router. Đọc và ghi [38 nhãn cần diễn giải](m1/screen.csv) theo ETP 1.1. Không thay nhãn trống của hai người chấm bằng nhãn sơ bộ.

Trong thư mục routerlab, dùng môi trường ToolSandbox, đặt PYTHONPATH gồm src, scripts và checkout SkillOrchestra. [Kiểm tra API-Bank](../../scripts/audit_skill_bank_parity.py), [chấm M1](../../scripts/rq2_m1_v1.py) và [tổng hợp](../../scripts/rq2_compare.py) chỉ đọc trace khi gọi như dưới đây. Cần checkout paper-apibank bên cạnh ChatDev cho M3 và M4 Nemotron. Các run và báo cáo cũ vẫn giữ riêng.

```text
python -B scripts/audit_skill_bank_parity.py
python -B scripts/rq2_m1_v1.py score --partial --screen reports/rq2_s42/m1/screen.csv
python -B scripts/rq2_compare.py
python -B -m pytest -q tests/test_rq2_comparison.py tests/test_bank_controls.py tests/test_skill_paper.py tests/test_skill_paper_merge.py
```
