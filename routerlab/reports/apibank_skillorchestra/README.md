# SkillOrchestra cho API-Bank

[Thử nghiệm V3, V3.1 và bản rút gọn trên Train-100](trial100/README.md) · [Kết quả theo task](trial100/paired.csv). V3.1 đạt coverage 87/100 với Jev và 85/100 với Nemotron. Đã tái sử dụng các phản hồi trùng khớp và giữ nguyên handbook. Đây là kết quả phát triển trên replay.

**Đã đóng băng Single đối chứng v1** cho các so sánh tiếp theo. Dùng `matched` với Qwen3.5-9B, tối đa 30 hành động, dừng sau 3 lần lặp, temperature 0, 512 token đầu ra, không reasoning và không có router. Giữ nguyên prompt, cách trình bày schema và Finish. Trên Train-100 giữ đúng 79 coverage, 21 Finish, 17 cùng đạt. Single cũ 8/100 chỉ dùng ghi nhận lịch sử. Không tinh chỉnh lại baseline khi phát triển SkillOrchestra.

[Khóa nguồn và 100 trace](single_matched_v1.lock.json) · [Kiểm tra ngoại tuyến](../../scripts/verify_apibank_single_matched.py) · [Thẩm định các cơ hội cải tiến](trace_audit/README.md). Script tổng hợp so sánh kiểm tra khóa trước khi xuất bảng. Đối với thí nghiệm ETP-242 sau này, dùng đúng chính sách đã khóa và đo lại trên môi trường native, không chuyển điểm Train-100 sang test.

Bản thích nghi cho khóa luận. Đã chạy [Jev và Nemotron trên Train-100](dev100/README.md) và [so sánh hai bản Single với SkillOrchestra trước và sau cải tiến](comparison100/README.md). Chưa chạy Gemini hay đo ETP trên 242 task. Không ghi đè baseline của bảng nghiên cứu đã khóa.

## Đợt phát triển 100 mẫu

[Runner Train-100](../../scripts/run_apibank_skill_dev100.py) sử dụng cùng handbook đã khóa, hai router trả phí, tối đa 12 luồng. Tổng phí 0,14029 USD khớp biến động số dư OpenRouter. Từ thư mục routerlab, trong môi trường bên dưới, chạy `& $py -B scripts/report_apibank_skill_dev100.py` để kiểm tra lại trace và journal có sẵn ngoại tuyến. Bảng dự toán bên dưới vẫn là dự toán trước chạy cho 20 và 242 task.

| Router | Proposer | Binder | Verifier | Số lần có thể chọn mode verify | Số lần chọn verify |
|---|---:|---:|---:|---:|---:|
| Jev 1.14 | 371 | 0 | 0 | 369 | 0 |
| Nemotron 3.5 Decision 8B | 362 | 7 | 0 | 367 | 0 |

Hai router có thay đổi mode nhưng gần như luôn giao cho proposer. Không thể suy ra lợi ích của việc chuyển chuyên gia từ chênh lệch coverage trong đợt này.

## Bốn cấu hình

| CLI | Router | Đầu ra điều phối |
|---|---|---|
| `gemini` | Gemini 3.8 Flash | Chọn cặp mode và worker, viết instruction theo ngữ cảnh |
| `control` | Gemini 3.8 Flash | Chọn cặp, dùng instruction cố định như DM |
| `jev` | Jev 1.14 | Chọn cặp bằng Decisions |
| `nemotron` | Nemotron 3.5 Decision 8B | Chọn cặp bằng Decisions, endpoint trả phí |

Đối chiếu hai DM với control để giảm ảnh hưởng của việc sinh chỉ dẫn. So với Gemini sinh chỉ dẫn là so sánh cấp hệ thống. Vẫn khác định dạng API chat và Decisions. Không dùng Progress, action masking theo lỗi hay reviewer LLM.

Cùng handbook, hệ số chi phí 0,1 và ba vai trò API-Bank dùng Qwen3.5-9B. Search giao proposer hoặc binder tìm schema, act giao proposer hoặc binder thực hiện một API, verify giao binder hoặc verifier soạn nháp nội bộ, answer giao proposer hoặc verifier trả lời qua Finish. Không có clarify vì các lượt của người dùng đã gộp. Worker vẫn tự sinh lời gọi. Trừ verify, hành động thực tế được chuyển nguyên vẹn cho parser, kể cả khi sai với mode. Giữ lỗi làm quan sát, không tự sửa. Khi chỉ còn một hành động môi trường, chỉ cho phép chọn answer. Khi chỉ còn một generation trong bước, bỏ verify. Giới hạn 10 hành động (kể cả Finish), 6 lần sinh mỗi hành động và 30 lần sinh worker cho một episode. Router tính phí riêng. Dừng sau 3 hành động giống hệt liên tiếp.

## Handbook và chống rò rỉ

- [Fit](../../scripts/fit_apibank_skill.py) gọi SkillHandbook, Skill, update_competence và as_prompt của checkout SkillOrchestra `be0603bc29f4656a1c301c2a5d78dc6f1d7a5bd4`. [Handbook](handbook.json) lưu ID phát triển, bộ đếm, prompt và hash. Runner chỉ gửi prompt tổng hợp. Dùng ổn định một handbook cho cả bốn nhánh.
- Chia Train-100 theo cấp độ và SHA-256 với seed 42. Fit 80 (53/14/13), validation 20 (13/3/4). Toàn bộ Train-100 từng dùng để phát triển LiteMAS. 20 task này chỉ tách khỏi lần fit handbook hiện tại. Không coi đây là tập kiểm định độc lập.
- Tận dụng trace đã khóa của ba nhánh Nemotron LiteMAS trên 80 task. Phát lại 739 bản nháp khác nhau, khử trùng lặp theo task, trạng thái công khai, role và văn bản. Search thành công khi mở thêm schema, act khi hoàn thành thêm một thao tác trong fixture, answer khi trả lời sau khi đã phủ đủ tool. Verify dùng độ hợp lệ của bản nháp tương ứng. Đây là proxy, không bảo đảm nội dung trả lời đúng.
- Bốn skill định nghĩa trước theo giao thức. Học thống kê năng lực và chi phí từ trace cũ, không chạy khám phá skill bằng LLM, thử phản thực có kiểm soát hoặc chọn Pareto như pipeline upstream. Phân bổ vai trò lịch sử chịu ảnh hưởng của Nemotron. Verifier chỉ có 9 mẫu verify và 1 mẫu answer. Bản Gemini là baseline thích nghi cùng handbook, không phải tái lập toàn bộ pipeline gốc.
- ETP-242 gồm 161/41/40 task. Chỉ đưa user, schema, lịch sử đã thực thi, nháp hiện tại và trạng thái điều phối cho mô hình. Đầu vào phải khớp hash đã khóa của Single 30. Dữ liệu test không dùng để fit. Script dự toán đọc trace lịch sử riêng và không ghi vào handbook. Không suy ETP từ finish, coverage hay điểm scorer. Thẩm định hậu nghiệm sau khi khóa trace.

## Dự toán USD

| Nhánh | Validation 20 | Test 242 | Tổng cơ sở | Tổng kịch bản cao |
|---|---:|---:|---:|---:|
| Gemini sinh instruction | 0,2275 | 2,4107 | 2,6382 | 7,1137 |
| Gemini control | 0,1929 | 1,9843 | 2,1772 | 6,9470 |
| Jev 1.14 | 0,0162 | 0,1480 | 0,1641 | 0,2551 |
| Nemotron 3.5 Decision 8B | 0,0162 | 0,1482 | 0,1644 | 0,2554 |
| Tổng bốn nhánh | 0,4528 | 4,6911 | 5,1439 | 14,5712 |

[Dự toán từng thành phần](estimates.csv). Dùng tokenizer Qwen2.5-Coder 3B có sẵn để xấp xỉ token payload. Dựng lại prefix từ lịch sử Single 30 trên 242 task, giới hạn 10 hành động, và từ nhánh LiteMAS Nemotron cũ cho 20 task proxy. Số lần dispatch mỗi nhánh ở kịch bản cơ sở là 98 và 1.197. Đây là dự toán theo lịch sử, không mô phỏng hành vi thật của router mới.

- Kịch bản thấp bỏ verify. Cơ sở thêm một verify ở bước đầu nếu chưa kết thúc. Hai kịch bản này giả định Gemini sinh 128 token mỗi lần khi viết instruction và 48 token khi chỉ chọn cặp. Kịch bản cao thêm một verify trước mỗi hành động chưa kết thúc và dùng 556 token đầu ra mỗi lần cho cả hai cấu hình Gemini, gần mức trung bình của trace SkillOrchestra cũ trên ToolSandbox. Đây không phải trần chi tiêu.
- Giá quy hoạch từ trace cũ, tính bằng USD/triệu token input và output. Qwen 0,085 và 0,125. Gemini 0,75 và 3,75. Jev và Nemotron 0,042 cho input, không cộng output riêng. Không giả định quota miễn phí. Giá thực tế, cache, reasoning, retry và chiều dài hội thoại có thể thay đổi. Không cộng phí dịch vụ bên ngoài hay công chấm ETP. Fit offline không phát sinh inference mới.
- Nên đo lại sau 20 task validation. Nếu chỉ cần Jev và Nemotron, hai nhánh hết khoảng 0,0324 USD cho validation và 0,2961 USD cho test. Nếu thêm Gemini sinh instruction, tổng cho cả hai tập là 2,9668 USD.

## Kiểm tra và chạy

Từ `routerlab`, dùng venv API-Bank hiện có. Lệnh dưới đây không yêu cầu thanh toán. Fit lại cần checkout SkillOrchestra, Train-100 và trace khóa tại `runs/apibank/dev100_nemotron_v1`. Ước tính cần thêm trace Single và tokenizer cục bộ. Runner đọc handbook đã tạo, không cần fit lại.

```powershell
$env:PYTHONUTF8 = '1'
$env:PYTHONPATH = 'src;scripts;tests'
$py = 'runs/apibank/venv/Scripts/python.exe'
& $py -B scripts/fit_apibank_skill.py
& $py -B scripts/run_apibank_skill.py --split validation
& $py -B scripts/run_apibank_skill.py --split test
& $py -B scripts/estimate_apibank_skill.py
& $py -B -m pytest -q -p no:cacheprovider tests/test_apibank_skill.py tests/test_apibank_etp30.py tests/test_apibank_dev100.py tests/test_apibank_nemotron.py
```

Ví dụ có tính phí cho hai DM trên 20 task phát triển, chỉ dùng khi đã duyệt ngân sách. Có thể thay danh sách router hoặc đổi split và run ID cho đợt riêng.

```powershell
& $py -B scripts/run_apibank_skill.py --split validation --routers jev nemotron --execute --run-id dm-val20-v1 --stop-usd 0.08
```

Runner cần OPENROUTER_API_KEY. Test dùng backend API-Bank hiện có, gồm dịch vụ từ điển và dịch thuật cho các task online. Mỗi run ID dùng riêng một tiến trình và một ledger. Ngưỡng dừng mềm theo run, giữ dự phòng tài khoản 0,16 USD. Chạy lại cùng tham số để tiếp tục khi giao thức khớp, không chạy hai bản song song trên cùng run. Nếu không xác định được phí một request, phải đối soát ledger trước khi tiếp tục. Không dùng thời gian của lượt khôi phục để báo latency toàn tập mà chưa cộng lại thời gian đã thực hiện.

Kết quả lưu tại `runs/apibank/skillorchestra/<run-id>` gồm protocol, ledger, journal, trace theo router và summary khi hoàn tất. Không công bố raw trace chứa dữ liệu tài khoản mô phỏng. ETP để trống đến khi duyệt hậu nghiệm. Xem [mã điều phối](../../src/routerlab/apibank/skillorchestra.py), [runner](../../scripts/run_apibank_skill.py) và [ước tính](../../scripts/estimate_apibank_skill.py).
