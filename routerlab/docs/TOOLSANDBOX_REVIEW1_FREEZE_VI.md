# ToolSandbox · Đợt test ghép cặp ts-review-1

[Kết quả 657 episode](../reports/toolsandbox_sr_v21/test_review1/README.md) · [Phạm vi phải chạy lại và dự toán](../reports/thesis_current/README.md) · [Hướng dẫn cả dự án](LITEMAS_CURRENT_VI.md)

## Đóng băng sau thực nghiệm

Giữ nguyên khóa trước inference. [Khóa phát hành](../configs/litemas/toolsandbox.review1.release.json) bổ sung mã băm các tệp hỗ trợ, dấu kiểm tra của 657 thư mục episode, báo cáo đối soát và [bản lưu mã nguồn](../reports/toolsandbox_sr_v21/toolsandbox-review1-source.zip). ZIP có mã Python và cấu hình kèm danh mục SHA-256, không gồm khóa dịch vụ, trace, tập dữ liệu, môi trường Python hoặc đầy đủ thư mục runs. Cần checkout nghiên cứu và dữ liệu nội bộ để kiểm tra toàn bộ.

Từ thư mục `routerlab`, chạy `python -B scripts/verify_toolsandbox_release.py` để kiểm tra ngoại tuyến bằng thư viện chuẩn. Script đọc tệp hiện hành, kiểm tra các khóa kế thừa, đối chiếu từng bằng chứng đã lưu và kiểm tra bản lưu ZIP. Không cần API key. Nếu nguồn thay đổi, giữ nguyên khóa này và phát hành phiên bản mới. Phiếu độc lập và báo cáo cập nhật phải được xuất ở thư mục riêng để giữ nguyên bộ số liệu sơ bộ đã khóa.

Khóa thực nghiệm chỉ bao phủ 9 cấu hình Single, M2 × 4 và M4 × 4. Fixed, Random và M1 × 4 cũ kết thúc sau trả lời theo giao thức khác. Magentic-One và SkillOrchestra cũ có lần điều phối vượt giới hạn 7 công cụ. Dùng dữ liệu cũ trong phụ lục có ghi điều kiện. Để đưa vào cùng bảng so sánh chính, cần chạy đủ mỗi dòng trên 73 ID. M3 vẫn hoãn.

## Phạm vi đã khóa trước inference

[Khóa SHA-256](../configs/litemas/ts_review1.lock.json) có mã `365b5ce7345dce284916a185d0d2103b79e9c63ec50896059c2272fd3d54a211`. Đợt mới nằm trong `runs/litemas_v2_1/ts_review1_test_s42`. Giữ nguyên kết quả cũ, 59 tệp khóa v1 và 82 tệp trong khóa offline v2. Không dùng pilot, train hoặc validation để bù điểm test.

| Phương pháp | Router | Reviewer | Số lượt |
|---|---|---|---:|
| Single | Không dùng | Không dùng | 73 |
| M2 LiteMAS Core | Jev 1.14, Nemotron 3.5 Decision 8B, Gemini Decision 1, DeepSeek V4.1 Flash 1214 | DeepSeek V4.1 Flash 1214 | 292 |
| M4 LiteMAS + Progress + SR | Cùng bốn router | Cùng reviewer | 292 |

Cả ba dùng Qwen3.5-9B, simulator cùng checkpoint, adapter hội thoại `ts-user-turn-1`, 73 task test seed 42, tối đa 12 lượt executor, 16 tool call, 7 call trên một lượt và 600 giây. Thứ tự xoay theo task trong lịch v2. Riêng lần này chia lịch cho 8 tiến trình dùng chung sổ chi, thay cho mặc định 6 của v2. Cần lưu ý khi so thời gian với các đợt khác. Giới hạn OpenRouter 3 USD cho cả đợt, giữ 0,16 USD. Giữ chỗ 0,025 USD cho mỗi yêu cầu đang xử lý. Chặn gửi tiếp khi chi phí chưa xác nhận. Không tự chạy lại episode đã tồn tại.

## Thay đổi kiểm soát

1. [ETP 1.1](TOOLSANDBOX_ETP_1_1_VI.md) đọc đủ câu thực gửi và tool thực thi. Mọi cấu hình có cùng quy tắc. Chấm sau khi khóa trace. Giữ nguyên evaluator gốc của ToolSandbox.
2. [Reviewer](../src/routerlab/ts_frozen.py) của M2 và M4 bổ sung ba câu trước định dạng trả về. Không thay schema, prompt các vai trò khác, luật routing hay quyền gọi tool.

> Request only the next feasible correction within this role's available tools and budget. Accept a necessary prerequisite when later arguments depend on its result. If another role must act, allow an accurate progress report and leave routing to the router.

3. M4 giữ adapter SR và schema đơn giản đã kiểm tra trong pilot. M2 giữ Core. Chênh lệch M4 so với M2 cùng router đo gói Progress và SR. Thiết kế này không tách được hiệu ứng riêng của SR hoặc riêng của prompt mới.

## Kiểm chứng và sử dụng

- Đã qua 155 kiểm thử offline và một fixture tích hợp cho từng cấu hình. Chạy `scripts/run_ts_review1.py` không tham số để xác minh khóa mà không gọi dịch vụ. Khóa được tạo một lần với `--freeze`.
- [Runner](../scripts/run_ts_review1.py) ghi file riêng cho mỗi episode, bảng chi SQLite, kết quả native và mã băm. Phản hồi hạ tầng được xử lý theo quy tắc retry v2. Trạng thái thiếu dữ liệu phải báo riêng. Không kéo kết quả từ lần chạy trước.
- Sau khi đủ lượt dùng `scripts/score_ts_review1.py` rồi `scripts/ts_review1_packets.py`. Trong lúc đang chạy, thêm `--partial` vào cả hai lệnh để xuất bản tạm riêng. Chỉ gửi thư mục `readers` cho người chấm. Bản trung gian có thể chứa vai trò nguồn trong nhật ký.
- Phiếu gồm `sha,pass,reason`. Điểm sơ bộ qua `--screen` kết hợp các ca đã đọc với các hậu điều kiện tự động. Cột ETP chính thức qua `--independent A.csv B.csv adjudication.csv` cần đủ hai phiếu chấm độc lập, phiếu thứ ba chỉ cho các bất đồng. Không tính thiếu nhãn thành trượt.
- Chi trả thực tế của đợt lấy từ SQLite, gồm simulator và các yêu cầu bị gián đoạn khi có phí. Token và thời gian hữu ích xét theo quy tắc ledger v2. USD chuẩn hóa để trống nếu thiếu giá khớp nhà cung cấp. Điểm native, candidate và ETP chính thức nằm riêng trong [thư mục báo cáo](../reports/toolsandbox_sr_v21/test_review1).
