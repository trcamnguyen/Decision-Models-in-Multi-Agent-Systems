# Magentic-One và SkillOrchestra trên ToolSandbox

Hai hệ thống dùng chung phiên bản ToolSandbox đã pin, cùng user simulator, Qwen3.5-9B cho worker và Gemini 3.8 Flash làm orchestrator mặc định. Chúng giữ vòng điều phối riêng và dùng chung lớp nối tool, hội thoại người dùng và evaluator. Cấu hình nằm trong [native_systems.yaml](../configs/toolsandbox/native_systems.yaml).

- **Magentic-One** chạy `MagenticOneGroupChat` của AutoGen 0.7.5. AutoGen tiếp tục quản lý Task Ledger, Progress Ledger, chỉ dẫn cho worker, phát hiện vòng lặp, lập kế hoạch lại và tổng hợp câu trả lời. Participant adapter dùng các tool thực tế của scenario.
- **SkillOrchestra** dùng thư viện gốc để khám phá skill, xây hồ sơ agent, tinh chỉnh handbook và chọn handbook theo chất lượng–chi phí. Vòng chạy ToolSandbox chuyển `search`, `act`, `verify`, `clarify` và `answer` thành các mode mà orchestrator có thể gọi cùng worker tương ứng. Port dùng chiến lược orchestrator đọc handbook rồi chọn trực tiếp mode và worker. Chương trình FRAMES gốc phục vụ một môi trường khác.
- Mặc định mỗi episode có tối đa 12 lượt điều phối worker, 16 tool call trong môi trường, 4 lượt hỏi người dùng và 600 giây. Số lượt gọi model của orchestrator được ghi riêng với token và tiền. Mỗi phương pháp quản lý handoff và số tool call bên trong một dispatch theo vòng chạy riêng.

## Môi trường và smoke test

Các lệnh dưới đây chạy trong thư mục `routerlab`, với cùng môi trường Python và phiên bản ToolSandbox dùng cho [protocol chính thức](TOOL_SANDBOX_OFFICIAL_PROTOCOL_VI.md). Cài thêm Magentic-One bằng `python -m pip install -e ".[toolsandbox-native]"`.

```powershell
$runner = 'python'
$config = 'configs\toolsandbox\native_systems.yaml'
$smoke = 'manifests\toolsandbox_smoke1_s42.json'

& $runner -m routerlab.cli toolsandbox native preflight --config $config --system magentic-one --manifest $smoke
& $runner -m routerlab.cli toolsandbox native preflight --config $config --system skillorchestra --manifest $smoke

& $runner -m routerlab.cli toolsandbox native run --config $config --system magentic-one --manifest $smoke --run-id smoke-native-s42 --resume
& $runner -m routerlab.cli toolsandbox native run --config $config --system skillorchestra --unguided --manifest $smoke --run-id smoke-native-unguided-s42 --resume
```

`--unguided` kiểm tra vòng chọn mode, công cụ và đầu ra cuối với cùng worker pool. Kết quả này đo cấu hình chưa có handbook. Dùng `--handbook` cho số liệu SkillOrchestra trong bảng so sánh.

Khi cài trên máy khác, dùng môi trường đang chạy RouterLab, cài `autogen-agentchat==0.7.5` và đặt checkout [SkillOrchestra](https://github.com/jiayuww/SkillOrchestra) ở đường dẫn `skillorchestra.upstream` trong config. Checkout phải ở commit `be0603bc29f4656a1c301c2a5d78dc6f1d7a5bd4`. `OPENROUTER_API_KEY` được đọc bằng cơ chế `.env` hiện tại. Các scenario cần dịch vụ bên ngoài dùng `RAPID_API_KEY` như ToolSandbox v1.

## Chạy so sánh

Magentic-One có thể chạy trực tiếp toàn bộ manifest 129. Bảng công bố dùng [43 task train](../manifests/toolsandbox_skillorchestra_train_s42.json), [13 task validation](../manifests/toolsandbox_skillorchestra_validation_s42.json) và [73 task test](../manifests/toolsandbox_skillorchestra_test_s42.json). Các biến thể cùng họ scenario nằm trong cùng split. Lệnh `split` bên dưới dùng để tạo tập mới. Để dùng đúng tập đã công bố, thay các đường dẫn train, validation và test trong lệnh chạy bằng các manifest tương ứng.

```powershell
$data = 'runs\toolsandbox\native-systems\skill-data-s42'

& $runner -m routerlab.cli toolsandbox native split --manifest manifests\toolsandbox_inventory_s42.json --output $data --seed 42

& $runner -m routerlab.cli toolsandbox native collect --config $config --train "$data\train.json" --test "$data\test.json" --output "$data\traces.json"
& $runner -m routerlab.cli toolsandbox native learn --config $config --traces "$data\traces.json" --test "$data\test.json" --output "$data\full_handbook.json"
& $runner -m routerlab.cli toolsandbox native select --config $config --handbook "$data\full_handbook.json" --validation "$data\validation.json" --test "$data\test.json" --output "$data\selected_handbook.json"

& $runner -m routerlab.cli toolsandbox native run --config $config --system magentic-one --manifest "$data\test.json" --run-id systems-test-s42 --resume
& $runner -m routerlab.cli toolsandbox native run --config $config --system skillorchestra --manifest "$data\test.json" --handbook "$data\selected_handbook.json" --run-id systems-test-s42 --resume
```

`collect` chạy các biến thể của worker theo mode được sử dụng và ghi từng trajectory dưới dạng SkillOrchestra. `learn` học handbook từ trace phát triển với ba vòng tinh chỉnh theo mặc định. Có thể dùng `--refinement-rounds 0` để kiểm tra nhanh các bước khám phá skill và xây hồ sơ. `select` chạy các ứng viên handbook trên validation rồi gọi bộ chọn gốc. Nhãn phát triển dùng `official similarity == 1`, còn bảng kết quả cuối chấm end-task pass theo [rubric v1](TOOL_SANDBOX_END_TASK_PASS_RUBRIC_V1_VI.md). Khoản chi phí thu trace, học handbook và chọn handbook thuộc giai đoạn thiết lập, nằm ngoài chi phí inference trong `public_trace.jsonl`.

Kết quả nằm ở `runs/toolsandbox/native-systems/<system>/<run-id>/`. `public_trace.jsonl` ghi quyết định, lượt worker, tool thực tế, hội thoại đã gửi, usage theo orchestrator/worker/user và thời gian. `private_eval.jsonl` chứa điểm official. `run_config.json` ghi cấu hình và hash của manifest và handbook để resume đúng cấu hình. Chấm ETP từ `tool_events` và `dialogue` đã lưu, dùng cùng rubric với các run v1.
