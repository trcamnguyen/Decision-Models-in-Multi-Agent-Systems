# Magentic-One và SkillOrchestra · Đối chiếu ToolSandbox với API-Bank

**Đã hoàn tất test** `ts_controls_ds_v1`. [Kết quả và ngoại lệ](../reports/controls_ds_v1/README.md) · [Đối chiếu bằng chứng](../reports/controls_ds_v1/parity.json) · [Mã chạy](../scripts/control_toolsandbox.py) · [SkillOrchestra](../scripts/control_ts_skill.py) · [Học và chọn handbook](../scripts/control_ts_learning.py) · [Kiểm thử](../tests/test_control_parity.py)

## Bản chuẩn

Đối chiếu với [bank_controls.py](../scripts/bank_controls.py), [bank_skill_control.py](../scripts/bank_skill_control.py), [bank_skill_learning.py](../scripts/bank_skill_learning.py) và protocol thực tế ở `runs/apibank/controls_ds_v1`. Bản v2 offline trước đây và [native_systems.yaml](../configs/toolsandbox/native_systems.yaml) dùng Gemini 3.8 Flash. Chúng được giữ để truy vết. Khi so sánh mới trên ToolSandbox, dùng `control_toolsandbox.context` và `control_toolsandbox.execute` trong thư mục scripts. Không dùng nhánh standalone cũ trong `litemas_v2.systems.unit` cho hai kết quả DeepSeek.

Magentic-One API-Bank đã có 242 bản ghi khớp mã băm, đạt sơ bộ 197/242 theo [tổng hợp](../runs/apibank/controls_ds_v1/magentic_results/summary.json). Có 1.539 yêu cầu điều phối và 605 yêu cầu worker thành công ở tầng dịch vụ. Một task hết token có bằng chứng ở attempt.json. SkillOrchestra được đối chiếu theo mã điều khiển và học hiện có trên API-Bank. Chưa xác nhận kết quả test cho nhánh này.

## Các thiết lập giữ chung

| Thành phần | Cấu hình hai benchmark |
|---|---|
| Điều phối và học kỹ năng | DeepSeek V4.1 Flash 1214, nhiệt độ 0, tắt reasoning, ưu tiên giá, tối đa 0,06 / 0,40 USD trên một triệu token vào / ra |
| Worker | Qwen3.5-9B, PrimeIntellect Flex, cấm fallback, tối đa 0,05 / 0,07 USD, nhiệt độ 0, tắt reasoning |
| Giới hạn sinh | Magentic-One 2.048, SkillOrchestra 1.024, học 4.096, worker 512 token mỗi lần gọi |
| Yêu cầu | Seed thí nghiệm 42, timeout 180 giây hoặc thời gian còn lại, retry hạ tầng một lần theo Wire v2, không tự khởi động lại episode |
| Magentic-One | AutoGen 0.7.5, cùng LedgerClient và participant, facts, plan, progress ledger, kiểm tra vòng lặp, lập kế hoạch lại và tổng hợp. Không thêm reviewer, Progress hoặc SR của LiteMAS |
| SkillOrchestra | Cùng revision upstream, học từ cặp khác worker, discovery, profiling Beta, tối đa ba vòng refinement và chọn Pareto. DeepSeek trả mode, trọng số kỹ năng và chỉ dẫn. Hàm `bank_skill_control.choose` tính năng lực có trọng số trừ 0,1 × USD worker trung bình. Nếu hòa, ưu tiên chi phí thấp hơn rồi xét tên vai trò |

Worker của hai đối chứng này được căn theo API-Bank. Các cấu hình LiteMAS ToolSandbox đã khóa có giới hạn sinh và chính sách provider khác. Phải công bố khác biệt này khi so sánh cấp hệ thống. M4 DeepSeek là cấu hình gần nhất về checkpoint. Mức giá trên là giới hạn trong request.

## Phần riêng của ToolSandbox

- Giữ 12 lượt dispatch, tối đa 16 tool call và 7 mỗi lượt, 600 giây cho một episode. AutoGen dùng `max_turns=11` theo cách đếm của 0.7.5. API-Bank có 10 action và dùng `max_turns=9`. Không chuyển nguyên cách đếm action chuỗi API sang môi trường có nhiều tool call trong một lượt.
- Giữ sáu vai trò, tool schema theo scenario, simulator Qwen riêng của ToolSandbox và tối đa bốn lượt hỏi làm rõ. Simulator có thể gọi `end_conversation`. Giữ kết thúc native của từng hệ khi phát câu trả lời cuối. Không ép hệ native đi qua STOP của LiteMAS. Điểm native được tính sau thực thi. ETP 1.1 đọc dialogue, tool_events và minefield.
- SkillOrchestra có bốn mode học. Search dùng vai trò tra cứu cá nhân hoặc thế giới. Act dùng vai trò thiết bị hoặc giao dịch. Verify dùng tra cứu cá nhân hoặc verifier, chỉ tạo bản nháp. Answer dùng vai trò giao dịch hoặc verifier, chỉ trả lời. Đây là lựa chọn ánh xạ của adapter. Search và act giới hạn theo quyền tool trong scenario. Clarify có duy nhất một chuyên gia nên không huấn luyện một cuộc thi giả giữa hai worker.
- Train/validation/test dùng đúng 43/13/73 ID, không dùng lại handbook Gemini hoặc handbook 80/20 của API-Bank. `explore` lưu trạng thái môi trường trước lần đầu một mode có hai worker hợp lệ. Nhánh thay thế khôi phục cùng trạng thái và chỉ dẫn, tránh thực hiện lại thao tác đã ghi. Không tạo nhãn giả khi thiếu cặp. `fit` gọi chính pipeline của API-Bank với mô tả mode ToolSandbox. `select` so ứng viên trên 13 validation theo native similarity bằng 1 và chi phí, lưu dấu kiểm tra của danh mục được chọn. Không dùng test để học hay chọn. Nếu thiếu bằng chứng cho mode hoặc worker, dừng trước test.
- Đã hoàn tất 43 task train, học và chọn [handbook 12 kỹ năng](../reports/controls_ds_v1/book.json) sau 39 lượt validation. Hai baseline có đủ 73 task test mỗi hệ. [Đối soát](../reports/controls_ds_v1/audit.json) xác nhận worker PrimeIntellect Flex. Ngoại lệ thử lại 429 được duyệt riêng cho đợt này và chỉ phát sinh trên validation.

## Kiểm tra offline

Từ routerlab trong môi trường ToolSandbox của dự án với src, scripts và checkout SkillOrchestra trong PYTHONPATH. Chạy `python -B scripts/check_control_parity.py` để đối chiếu mã, chi phí giả định và nhật ký. Dùng `python -B -m pytest -q tests/test_control_parity.py tests/test_bank_controls.py` để kiểm tra phản hồi giả. Dùng `python -B scripts/verify_toolsandbox_release.py` để xác nhận bản ts-review-1 vẫn nguyên vẹn. Các lệnh trên không gửi yêu cầu inference.

## Dự toán trước khi chạy, giữ để đối chiếu

Chi phí lịch sử 3,301 USD và 1,197 USD thuộc hai cấu hình Gemini cũ. Tổng dự toán cũ 6,039 USD cho tám dòng không còn áp dụng cho cấu hình mới. Giữ số token đầu vào/ra đã ghi của từng vai trò trên 73 ID, tính thử theo mức tham chiếu API-Bank 0,04 / 0,08 cho DeepSeek và 0,0425 / 0,0625 cho Qwen, cộng chi phí user simulator lịch sử. Kịch bản tải cao dùng trần giá và nhân đôi lượng sử dụng.

| Chỉ riêng 73 test | Tham chiếu USD | Tải cao USD |
|---|---:|---:|
| Magentic-One | 0,230 | 0,883 |
| SkillOrchestra | 0,088 | 0,294 |

Đây là phép thay giá trên lượng token cũ, chưa đo độ dài thực tế của luồng mới. Không dùng tổng hai dòng làm ngân sách trọn gói. Chưa gồm explore trên 43 task, học handbook, chọn trên 13 task, thử nghiệm dịch vụ hoặc phí ngoài OpenRouter.
