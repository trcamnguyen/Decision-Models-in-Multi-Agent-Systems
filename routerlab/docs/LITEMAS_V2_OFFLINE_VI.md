# LiteMAS v2 · Bàn giao bản ứng viên ngoại tuyến

[Thiết kế đã chốt](LITEMAS_V2_HANDOFF_VI.md) · [Kết quả và dự toán](../reports/litemas_v2/README.md) · [Cấu hình](../configs/litemas/v2.json) · [Khóa ngoại tuyến](../configs/litemas/v2.offline.lock.json)

## Phạm vi và phiên bản

Giữ worktree tại nhánh codex/mbpp-dynamic-routing, HEAD 810efb9 lúc kiểm kê. Không thay thế file nguồn, khóa, prompt hay kết quả v1. Xác minh riêng 59 tệp v1 trước khi băm v2. Đã đối chiếu rồi lấy nguyên tệp action_edit.py, structured_regeneration.py, run_apibank_progress_sr.py, test_apibank_structured_regeneration.py và [tài liệu](APIBANK_PROGRESS_SR_VI.md) từ [commit 158179b](https://github.com/trcamnguyen/Decision-Models-in-Multi-Agent-Systems/commit/158179b74d00037dcf0b765426b020ff66ea508a) của nhánh codex/apibank-dynamic-routing. Không cần checkout paper để thực thi chính sách mới. Kho lưu trữ cũ chỉ cần khi tái kiểm kê các trace Nemotron.

Dùng Python 3.11. Môi trường native có AutoGen 0.7.5 và ToolSandbox c8571d7854316d2e1c5f288e59fe1e34e53f6dd1. Môi trường API-Bank chứa Sentence Transformers và MiniLM. SkillOrchestra ở revision be0603bc29f4656a1c301c2a5d78dc6f1d7a5bd4. API-Bank native ở faf754671f5b850e1b4d1ff870db37a6a2480df6. Không ghi đè môi trường đã cài. Các thư mục runs/ và checkout SkillOrchestra là tài sản cục bộ, cần chuẩn bị riêng khi chuyển máy.

## Hợp đồng triển khai

- [Chính sách API-Bank](../src/routerlab/litemas_v2/apibank.py) gọi mã SR đã công bố. M1 dùng route_only. M2, M3, M4 lần lượt dùng core, progress và structured. Giữ nguyên bộ 10 trường, hai lần sửa, 6 lượt sinh mỗi quyết định hành động, 30 lượt sinh gồm reviewer trên 10 hành động. Strict chỉ có M2 và M4, 6 lượt sinh mỗi điểm, không Finish. Không truyền example. Không nhập Instruction Only vào bảng. Runner độc lập của commit gốc chỉ dành cho tái kiểm chứng giao thức cũ.
- [Bộ chọn](../src/routerlab/litemas_v2/decisions.py) giữ câu hỏi và thứ tự hành động của benchmark. Jev, Nemotron và Gemini dùng hợp đồng choice. DeepSeek 1214 dùng JSON schema giới hạn enum, 256 token. Dùng cùng endpoint và checkpoint giữa ROUTE và SCREEN, tách ngữ cảnh reviewer. Kiểm tra model yêu cầu, model trả về, dấu hiệu cắt ngữ cảnh và từ chối. Không đổi checkpoint khi lỗi. Việc nhà cung cấp còn phục vụ và hỗ trợ schema phải kiểm tra lại trước pilot.
- [ToolSandbox](../src/routerlab/litemas_v2/toolsandbox.py) giữ dispatcher và parser native. M4 chỉ thay lần sinh sau REVISE. Dùng danh sách tool thực sự được cấp ở lần đó, chỉ số từ 0. Kiểm tra toàn bộ mảng trước khi tạo proposal. Sai chỉ số, schema, cỡ batch, khóa lặp hoặc sai dạng được giữ nguyên cho SCREEN. Nếu một bản sửa sai vẫn được giải phóng, báo InvalidRepair vào executor_error, không gửi nội dung nội bộ. Nhánh response nhận câu hỏi thuần kết thúc bằng dấu hỏi và đưa vào needs_input, hoặc nhận chuỗi báo cáo JSON native để giữ nguyên trạng thái và chứng cứ. Chỉ cơ chế native quyết định có hỏi user hay không. Không ép STOP hay tự sửa action.
- [Các hệ thống](../src/routerlab/litemas_v2/systems.py) giữ 12 dispatch, 16 tool, tối đa 7 mỗi dispatch, deadline thực 600 giây, không có trần 30 lượt sinh ở ToolSandbox. Với hai baseline native, giữ giới hạn phụ 4 lượt tương tác user và các mức trần model gốc. Không kéo dài deadline khi retry. Dùng [Maps Data3](../src/routerlab/litemas_v2/maps.py) qua adapter refresh gốc, cache tách riêng chỉ với endpoint và tham số trùng khớp. Sổ simulator tách khỏi phí hệ thống.
- Single API-Bank theo matched v1 với 30 hành động và dừng khi lặp ba lần. Fixed theo proposer rồi verifier, tối đa 20 lượt sinh. ToolSandbox Single theo official_single_cap7. Fixed theo thứ tự gốc của BaselinePolicy rồi STOP. Random lấy đều trên các lựa chọn của M1, gồm STOP khi M1 cho phép. Seed 42, tùy chọn 43 và 44 ngoài dự toán. Dùng SHA-256 của seed và ID để không phụ thuộc thứ tự worker.
- Cả hai baseline điều phối độc lập dùng Gemini 3.8 Flash làm orchestrator và Qwen3.5-9B làm worker. API-Bank Magentic-One dùng nhóm AutoGen thật và sổ kế hoạch gốc, mỗi lần giao việc cho một trong ba expert thực thi một hành động, dừng khi Finish, lặp ba lần hoặc 10 hành động. Có thể trả thông điệp cuối của orchestrator, nhưng không tạo hiệu ứng tool từ thông điệp đó. SkillOrchestra API-Bank dùng bản thích nghi học handbook từ 80 task, giữ 20 ngoài tập fit, quyết định mode, worker và chỉ dẫn. ToolSandbox dùng native_magentic và native_skills cùng selected_handbook học trên 43 và chọn trên 13 ID. Không dùng biến thể DM. Đối chiếu với các baseline này đo cả hệ thống.

## Đo và chấm

[Wire](../src/routerlab/litemas_v2/transport.py) nhận một hàm gửi một lần do caller cấp. Không có sender trả phí mặc định. Mỗi worker là một process riêng do API-Bank thay lớp môi trường theo phạm vi và dùng cwd upstream. Không chạy nhiều task đồng thời trong một process. Khi làm pilot dùng 6 process, xoay cấu hình theo ID, một lần thử lại ở tầng gửi sau 2 giây nếu hạ tầng lỗi. Không retry do kết quả thấp hoặc vi phạm nghiệp vụ. Không tự động chạy lại toàn episode. Lưu trace, journal và đánh giá tách riêng, không đưa nhãn vào agent. Dừng khi phát hiện đổi checkpoint. Dùng trần thời gian theo benchmark, kể cả khi đã loại một phần thời gian chờ khỏi số đo.

[Ledger](../src/routerlab/litemas_v2/metrics.py) tính hợp khoảng lỗi và chờ trong biên task, bảo toàn khoảng xử lý hữu ích chồng lấn. Chỉ giữ attempt hợp lệ, lưu hóa đơn mọi attempt. Thời gian gồm simulator và lỗi nghiệp vụ, kết thúc trước evaluator. Với Strict tách checker ra sau khi nộp. Với giá riêng cho cache phải có phân rã usage. Thiếu dữ liệu trả về N/A. Không cộng token reasoning hai lần. Tính USD và token của hệ giải, kể cả orchestrator và các sửa sai, loại simulator và chi phí phát triển. Với task trượt vẫn tính đủ tài nguyên. Phép gộp lấy trung bình mỗi task qua seed trước. [Sổ kiểm kê](../reports/litemas_v2/matrix.csv) có tổng nội bộ và số mẫu thiếu.

[Chấm sau khóa](../scripts/score_litemas_v2.py) dùng checker Strict native trên đủ 447 điểm của 150 hội thoại. Ghép ToolSandbox theo ID giữa trace và evaluator, giữ similarity, milestone và minefield. Chấm ETP theo [API-Bank](APIBANK_ETP_V1_VI.md) và [ToolSandbox](TOOL_SANDBOX_END_TASK_PASS_RUBRIC_V1_VI.md). Đóng băng danh sách nhiệm vụ và rubric. Không loại thêm theo kết quả. Tệp paired_inputs dùng cùng nguồn cho từng cặp, Strict dùng ID hội thoại làm cụm.

[Phân tích](../src/routerlab/litemas_v2/analysis.py) dùng McNemar hai phía cho ETP, hoán vị dấu theo hội thoại cho Strict, bootstrap ghép cặp 10.000 lần và hiệu chỉnh Holm theo giao thức, họ RQ và chỉ số. Hoãn kiểm định khi thiếu ô. Mẫu chấm mù chính thức được rút một lần khi đủ trace. Dùng seed 42, chọn 3 trace mỗi nhóm định trước trong từng benchmark tự chủ, tổng 18. Chấm thêm toàn bộ cặp bất đồng M2–M4 Jev và Nemotron, đánh dấu trùng và báo tách khỏi mẫu ngẫu nhiên. Tệp blind_plan_private hiện là bản thử trên các ô có sẵn, giữ riêng khỏi người chấm. Không gửi ID, model, điểm cũ hay thứ tự gốc. Hai người chấm độc lập, người thứ ba giải quyết bất đồng. Báo đồng thuận và kappa khi đủ nhãn. Chưa có hai người chấm. Các chỉ số hành vi giữ cả tử số và mẫu số.

## Chạy lại ngoại tuyến

Chạy từ routerlab. Không cần nạp khóa dịch vụ.

```powershell
$env:PYTHONUTF8='1'
$env:PYTHONDONTWRITEBYTECODE='1'
$env:HF_HUB_OFFLINE='1'
$env:PYTHONPATH='src;scripts'
$api=(Resolve-Path runs/apibank/venv/Scripts/python.exe).Path
$ts=(Resolve-Path ../.codex-tmp/toolsandbox-native/Scripts/python.exe).Path
& $api -B scripts/verify_litemas_v1.py --benchmark apibank
& $api -B scripts/verify_litemas_v1.py --benchmark toolsandbox
& $api -B scripts/verify_apibank_single_matched.py
& $api -B scripts/run_apibank_progress_sr.py --protocol strict --router jev --arm structured
& $api -B scripts/run_apibank_progress_sr.py --protocol etp --router nemotron --arm structured
$env:PYTHONPATH+=';'+(Resolve-Path runs/apibank/venv/Lib/site-packages).Path
$tests=Get-ChildItem tests -File | Where-Object { $_.Name -match '^test_(apibank.*|litemas_core|litemas_toolsandbox|experiment_matrix|toolsandbox_native|v2_protocol)\.py$' } | Select-Object -ExpandProperty FullName
& $ts -B -m pytest -q -p no:cacheprovider $tests
& $ts -B scripts/run_litemas_v2.py --smoke
& $ts -B scripts/verify_litemas_v2.py
```

Nếu cần tái lập sổ kiểm kê, biến $archive trỏ vào thư mục routerlab của bản lưu thí nghiệm independent242. Dùng đường dẫn đã lưu trong biến của máy chạy. Dữ liệu đầu vào bắt buộc khớp mã băm. Lệnh verify_legacy_jev_sr cô lập tên module của paper trùng tên module đã công bố, giữ nguyên mã nguồn cũ. Chạy các lệnh sau trước khi kiểm tra lại khóa nếu bổ sung tài sản chưa có trên máy.

```powershell
& $api -B scripts/verify_legacy_jev_sr.py --archive $archive
& $api -B scripts/audit_litemas_v2.py --archive $archive
& $api -B scripts/audit_sandbox_v2.py
& $api -B scripts/price_litemas_v2.py --archive $archive
& $api -B scripts/matrix_litemas_v2.py
& $api -B scripts/run_litemas_v2.py --queues
```

## Cổng trước khi trả phí

1. Cần hạn mức mới và quyền dùng dịch vụ ngoài. Không tự dùng hạn mức cũ. Chưa kiểm tra số dư trực tuyến.
2. Kiểm tra giá, endpoint, provider, tier, hỗ trợ đầu ra và khả năng cấp phát 6 worker. Gắn sender có bộ giữ tiền dùng chung, ghi phí từng HTTP attempt và xử lý hóa đơn chưa xác định. Đường chạy hiện tại chủ ý chỉ nhận sender do caller cung cấp. Không dùng runner trả phí cũ thay cho đường đo v2.
3. Chạy pilot trên hàng đợi riêng, đo thời gian và giá với tải thật. Không dùng Strict test chỉnh prompt. Chốt các điều kiện còn thiếu, cập nhật dự toán, tạo khóa sản xuất riêng sau khi duyệt. Chỉ sau đó mới thu thập các hàng chính. Nếu thay đổi provider hoặc chính sách thì kiểm tra lại điều kiện kế thừa từng cột.
