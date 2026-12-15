# Tái lập thí nghiệm ToolSandbox v1 trên 129 task

Báo cáo này dùng 129 scenario gốc trong [manifest seed 42](../manifests/toolsandbox_inventory_s42.json), evaluator ToolSandbox tại revision `c8571d7854316d2e1c5f288e59fe1e34e53f6dd1` và backbone Qwen3.5-9B. Các router dùng state `current_state_v1` ở chế độ `evidence_only`. Single agent dùng cấu hình baseline E1 trong run gốc. Tổng ngân sách là 12 lượt executor và 16 tool call mỗi task. Với dynamic routing, mỗi dispatch có tối đa 7 tool call. Single agent có thể sử dụng phần còn lại của ngân sách 16 trong một dispatch.

## Cài đặt và cấu hình API

Chạy từ thư mục `routerlab` với Python 3.11.

```powershell
python -m pip install -e ".[toolsandbox,dev]"
python -m pip install --no-deps "git+https://github.com/apple-aiml-research/ToolSandbox.git@c8571d7854316d2e1c5f288e59fe1e34e53f6dd1"
```

Đặt `OPENROUTER_API_KEY` và `RAPID_API_KEY` trong file `.env` cục bộ hoặc biến môi trường. ToolSandbox dùng RapidAPI cho các scenario cần dữ liệu map, thời tiết, cổ phiếu hoặc tiền tệ. Backend đổi tiền được mô tả trong [hướng dẫn ToolSandbox](TOOL_SANDBOX_RUN_GUIDE_VI.md).

## Chạy đủ 129 task

```powershell
python -m routerlab.cli toolsandbox preflight --config configs/toolsandbox/v1_report/single.json
python -m routerlab.cli toolsandbox run --config configs/toolsandbox/v1_report/single.json --run-id full129-v1-s42
python -m routerlab.cli toolsandbox run --config configs/toolsandbox/v1_report/jev114.json --run-id full129-v1-s42
python -m routerlab.cli toolsandbox run --config configs/toolsandbox/v1_report/gemini.json --run-id full129-v1-s42
```

Chọn file khác trong [bộ 14 cấu hình](../configs/toolsandbox/v1_report/) để chạy các phương pháp còn lại. Thêm `--resume` khi tiếp tục với cùng cấu hình và run ID. Có thể chia shard bằng `scripts/run_toolsandbox_sharded.py`.

```powershell
python scripts/run_toolsandbox_sharded.py --config configs/toolsandbox/v1_report/gemini.json --run-id full129-v1-sharded-s42 --workers 4
```

Kết quả nằm trong `runs/toolsandbox/v1-report/<method>/<run_id>/`. `public_trace.jsonl` lưu trajectory. `private_eval.jsonl` lưu kết quả evaluator. `summary.json` lưu thống kê. Bản v1 có đo thời gian ghi `solve_seconds` vào hai trace và `mean_solve_seconds` vào summary. Những lượt cũ dùng mốc thời gian ghi file được đánh dấu riêng trong bảng để tiện đối chiếu.

## Kết quả và cách chấm

- [Bảng kết quả của 14 phương pháp](results/toolsandbox_v1/toolsandbox_results_129.md)
- [Chi phí và nhãn end-task pass theo task](results/toolsandbox_v1/toolsandbox_results_129_audit.json)
- [Rubric End-task Pass v1](TOOL_SANDBOX_END_TASK_PASS_RUBRIC_V1_VI.md)
- [Báo cáo đánh đổi chất lượng và chi phí](TOOL_SANDBOX_V1_PERFORMANCE_COST_REPORT_VI.md)

Evaluator gốc tính similarity và milestone similarity. End-task pass trong bảng dùng rubric và nhãn audit đã rà soát. Các checkpoint remote và dữ liệu tool trực tiếp có thể thay đổi giữa các lần tái lập.
