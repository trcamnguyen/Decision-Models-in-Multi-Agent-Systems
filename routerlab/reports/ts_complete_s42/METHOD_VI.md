# ToolSandbox · Hồ sơ kiểm định ETP bằng AI

## Dữ liệu và phạm vi

Đơn vị chấm là một task chạy với một cấu hình ở seed 42. Tập test có 73 ID, mỗi cấu hình dùng đúng một lần mỗi ID. Có 19 cấu hình và 1.387 trace. Không gộp train, validation hay kết quả chạy thử. Ma trận giữ nguyên 29 dòng API-Bank ở mốc RQ2.

| Nguồn trace | Số lượt | Nội dung |
|---|---:|---|
| [ts-review-1](../toolsandbox_sr_v21/test_review1/episodes.csv) | 657 | Single, M2 và M4 với bốn router |
| [M1 đợt trước](../rq2_s42/m1/partial_episodes.csv) | 146 | Nemotron và DeepSeek |
| [Magentic-One](../controls_ds_v1/episodes.csv) | 73 | Chỉ lấy Magentic-One, áp dụng [đính chính trước đây](../skill_paper_s42/adjudication_delta.csv) khi đối chiếu điểm cũ |
| [SkillOrchestra](../skill_paper_s42/corrected/test.csv) | 73 | Chỉ bản đã sửa, handbook đã chọn, chỉ phí test |
| [Đợt bổ sung](../../configs/litemas/ts_complete_s42.json) | 438 | M1 Jev và Gemini, Fixed, Random, M3 Jev và Nemotron |

M1 chỉ điều phối. M2 thêm screening và review khi cần. M3 có thêm Progress. M4 thêm Structured Regeneration (SR) vào M3. Đợt mới dùng cùng adapter hội thoại ts-user-turn-1, cùng giới hạn 12 lượt giao việc, 16 lần gọi tool, tối đa 7 lần trong một lượt và 600 giây. M3 dùng prompt reviewer ts-review-1. Không thay prompt gốc hay chính sách của các phương pháp. Hai baseline dùng LLM điều phối có giao thức riêng. Cần diễn giải theo toàn hệ khi so với các baseline đó.

## Chấm mù

1. [Khâu tạo hồ sơ](../../scripts/ts_blind_s42.py) kiểm tra mã băm trace, đánh giá native, tài nguyên và tập ID. Mỗi bên nhận thứ tự ngẫu nhiên và mã riêng. Hồ sơ gồm yêu cầu, công cụ sẵn có, các câu đã gửi và lời đáp, sự kiện thực thi, tiêu chí nhiệm vụ và minefield. Ẩn phương pháp, router, điểm cũ, điểm similarity tổng, chi phí và thời gian. Nội dung hội thoại vẫn có thể gợi ý phong cách của hệ thống.
2. Hai tác tử AI đánh giá riêng theo [rubric](../../docs/TOOL_SANDBOX_END_TASK_PASS_RUBRIC_V1_VI.md) và [ETP 1.1](../../docs/TOOLSANDBOX_ETP_1_1_VI.md). Dùng mã xử lý nhóm trường hợp rõ ràng và đọc bằng chứng cho trường hợp cần diễn giải. Một tác tử AI thứ ba nhận các ca bất đồng với mã mới, không có phiếu hay lý do của A và B. Chốt nhãn theo đồng thuận hoặc phán quyết thứ ba. Kiểm tra minefield và điều kiện bắt buộc có câu trả lời, ngoại trừ tác vụ ghi trạng thái.
3. [Phiếu và lý do](audit.csv) ghép lại sau khi chấm. [Mã băm](review_receipt.json) dùng để kiểm tra phiếu, rubric và gói bằng chứng. [Mức đồng thuận](agreement.csv) đo trước phân xử. Kappa mô tả độ nhất quán, không đo trực tiếp độ chính xác. Các phiên AI có thể cùng mắc lỗi. Kết quả mang nhãn AI, chưa đáp ứng điều kiện hai người thật và người phân xử trong giao thức ban đầu.
4. [So sánh với điểm cũ](old_vs_ai.csv) chỉ xét 949 trace giữ nguyên. [Sàng lọc tự động](partial_episodes.csv) trên 438 lượt mới còn 180 trường hợp cần xem xét. Tiền tố partial thuộc công cụ sàng lọc, cả 438 đều có bản ghi. Kết luận dùng phiếu trên toàn bộ 1.387 trường hợp. Native similarity báo riêng.

## Đối soát và ngoại lệ

- Đợt chạy có 427 trace khóa trực tiếp và [11 lượt khôi phục hoặc bổ sung](recoveries.csv). Một kiểm tra sau thực thi do người triển khai thêm đã áp nhầm giới hạn 4 lượt simulator cho cả M1, Fixed và Random, gây mất bản ghi cuối ở ba lượt. Giới hạn này không thuộc ngân sách chung. Không thay đổi số lượt giao việc, tool hay thời gian khi bổ sung.
- Tiến trình bị ngắt giữa 8 episode M3. Một ca tái tạo đủ 48 phản hồi, ba ca giữ nguyên lần lượt 9, 1 và 1 phản hồi rồi tiếp tục. Chỉ sử dụng lại khi mã băm yêu cầu giống hệt. Loại thời gian phát lại khỏi báo cáo, không suy diễn thời gian gốc. Hai ô M3 có 71/73 quan sát thời gian hợp lệ, để trống trung bình toàn ô.
- Bảy ca còn lại gồm ba lỗi lưu và bốn ca M3 không khớp chuỗi yêu cầu. Người dùng duyệt ngoại lệ chạy lại đúng bảy lượt, giữ nguyên nhật ký gốc, không chọn kết quả theo điểm. [Phân tích độ nhạy](restart_sensitivity.csv) bỏ cùng 6 ID có chạy lại khỏi cả 19 cấu hình, còn 67 task mỗi ô. Hai lượt chạy lại thuộc cùng một ID.
- Random có hai lượt chọn STOP ngay từ bước đầu. Kiểm tra 0 lần gọi, 0 token, 0 phí và không có phản hồi trong sổ trước khi [đọc bằng chứng](../../scripts/ts_score_complete_s42.py). Cả hai thuộc mẫu chấm.
- [Sổ phí](ledger.csv) tính toàn đợt gồm simulator và 0,028132 USD phí đã biết của các bản gốc bị thay thế. [Bảng tổng hợp](summary.csv) chỉ tính phản hồi của lần hợp lệ để so sánh. Bốn trường phí thiếu của SkillOrchestra lấy từ sổ phí test đã đối soát theo mã băm. Để trống USD chuẩn hóa khi thiếu bảng giá phù hợp.
- [Đối soát tài khoản](account.json) ghi 7.754 phản hồi thành công có phí tổng 1,119190 USD. Bảy yêu cầu đang xử lý lúc gián đoạn có trạng thái nội bộ −1. Sổ ngân sách tạm tính tối đa 7 × 0,025 USD cho chúng, đưa tổng giữ chỗ và phí lên 1,294190 USD trong trần 1,65 USD. Số dư từ 2,654190 xuống 1,534189 USD sau cập nhật. Chênh lệch với biên nhận là 0,000810 USD, chưa xác định đến từng yêu cầu. Không cộng phí giữ chỗ lần nữa vào số dư đã giảm. Các khoản ngoài OpenRouter chưa đo.

## Cách đọc kiểm định

[Bảng so sánh](contrasts.csv) dùng chênh lệch bên phải trừ bên trái. Đơn vị ghép là ID test. Giữ các biến thể cùng nhóm trong bootstrap và phép hoán vị dấu, 29 nhóm, 10.000 lượt, seed 42. Khoảng tin cậy 95% theo từng cặp, giá trị p hai phía hiệu chỉnh Holm theo từng metric và họ phép thử. RQ1 có 5 baseline so với Jev trong mỗi workflow. RQ2 so các router trong từng workflow. RQ3 có 8 đối chiếu chung, gồm M2 → M3 và M3 → M4 trên Jev, Nemotron cùng M2 → M4 trên cả bốn router. [Độ nhạy theo bên chấm](judge_sensitivity.csv) dùng số task đạt chênh nhau trước và sau phân xử.

Kết quả phản ánh một seed, có công cụ phụ thuộc thời điểm và các đợt thu thập khác nhau. Không coi 1.387 trường hợp là 1.387 nhiệm vụ độc lập. Với Gemini và DeepSeek chỉ có đối chiếu gộp M2 → M4. Khoảng cách M3 → M4 trên hai router có đủ dữ liệu đo thay đổi ở cấp workflow, chưa chứng minh nguyên nhân cho từng hành động.

## Tái kiểm tra offline

Từ thư mục routerlab với môi trường ToolSandbox đã cài và đường dẫn src, scripts, chạy các lệnh sau khi đã có dữ liệu gốc, khóa ghép riêng và phiếu. Chúng không gọi mô hình. Giữ riêng khóa ghép khi tổ chức vòng đọc khác.

```powershell
python -B scripts/ts_score_complete_s42.py
python -B scripts/ts_results_s42.py billing
python -B scripts/ts_results_s42.py report
python -B -m pytest -q tests/test_ts_complete_s42.py tests/test_rq2_comparison.py
```
