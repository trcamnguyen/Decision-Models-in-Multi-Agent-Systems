# Jev-LiteMAS trên ToolSandbox

Bản cài lại theo mô tả của paper (arXiv 2610.21411v2), không phải bản gốc: paper không công bố code, prompt, rubric hay ngân sách của run chính. Chạy trên harness chính thức cap-7 với đúng expert pool của các router đã báo cáo. [Thiết kế harness](TOOL_SANDBOX_OFFICIAL_DESIGN_VI.md) · [Protocol](TOOL_SANDBOX_OFFICIAL_PROTOCOL_VI.md)

## Các file

| File | Nội dung |
|---|---|
| [litemas.py](../src/routerlab/litemas.py) | Lõi Algorithm 1 và `DecisionModel`. Không phụ thuộc ToolSandbox hay nhà cung cấp model |
| [toolsandbox/litemas.py](../src/routerlab/toolsandbox/litemas.py) | State cho router, screener, reviewer; lượt sửa; log |
| [litemas_jev114.yaml](../configs/toolsandbox/litemas_jev114.yaml) | Cấu hình với Jev 1.14 |
| [toolsandbox_litemas_dev8_s42.json](../manifests/toolsandbox_litemas_dev8_s42.json) | 8 task để chạy thử, lấy từ tập train và validation của SkillOrchestra, không có task nào trong 73 task test |

## Luồng

```mermaid
flowchart TD
    A[Đề bài, state rỗng] --> R[Router chọn expert hoặc STOP]
    R --> E[Expert chạy trọn một lượt]
    E --> S[Screener: pass hoặc escalate]
    S -->|pass| R
    S -->|escalate| V[LLM reviewer: accept hoặc revise]
    V -->|accept| R
    V -->|revise| F[Chính expert đó sửa]
    F --> S
    R -->|STOP| Z[Gửi phản hồi và kết thúc]
```

## Thời điểm review

Review sau khi expert chạy xong lượt, gồm cả các lời gọi tool, và trả artifact. Đây là thứ tự của Algorithm 1: expert chạy (dòng 3), cập nhật state (dòng 4), rồi screen (dòng 7). Paper không nêu tool được thực thi lúc nào; việc tool đã chạy trước khi screen là hệ quả của cách áp dụng vào ToolSandbox. Lệnh ghi sai vì vậy không hoàn tác được, lượt sửa chỉ làm tiếp từ trạng thái hiện tại.

Biến thể duyệt lệnh ghi trước khi chạy nằm ở nhánh `codex/toolsandbox-jev-litemas-preexec`, kết quả dev ở [README](results/toolsandbox_litemas_dev/README.md).

## Quyết định của nhóm

| Mục | Giá trị |
|---|---|
| Expert pool | Pool cap-7. Test so hash với pool tính từ commit `781c4bb` |
| Router và screener | `typesafe/jev-1.14` qua OpenRouter, câu hỏi dạng choice, lấy lựa chọn của model, không đặt ngưỡng |
| Reviewer | `deepseek/deepseek-v4-flash-0731` qua OpenRouter, nhiệt độ 0, tắt reasoning |
| Ngân sách | B = `budget.max_executor_steps` = 12. Mỗi lượt expert, sửa hoặc review tính 1. Vẫn giữ trần 16 tool call mỗi task và 7 mỗi lượt |
| State router | Payload cap-7 cộng `expert_outputs`: đầu ra mọi lượt, kết quả screen và review. Không cắt thêm |
| Lượt đầu | Router chọn, không có STOP |
| Đầu vào screener và reviewer | Giống hệt nhau: hội thoại, rubric, artifact của lượt, và đầu ra các lượt trước làm ngữ cảnh. Thay mục 10.3 của đặc tả, quyết định ngày 18/12/2026 |
| Rubric | 6 tiêu chí và 1 quy tắc chung, đóng băng ngày 18/12/2026, hash `63fa284a3d3a…`, có test khóa. Screener và reviewer dùng chung |
| Người sửa, điểm review | Expert vừa làm lượt đó; mọi lượt |

## Khác Algorithm 1

1. Expert đầu do router chọn. Paper đặt sẵn ở bước khởi tạo.
2. `strict_budget: true` kiểm tra ngân sách trước khi sửa, nên không bao giờ vượt B.
3. `stop_guard: true` giữ luật của harness cap-7: nếu router chọn STOP khi chưa có phản hồi hoặc thao tác hoàn tất, harness hỏi lại một lần; STOP lần hai thì kết thúc với `stop_incomplete`. Đặt `false` để STOP kết thúc ngay như paper.

## Lựa chọn khi cài đặt mà paper không nói

- Một lượt expert gồm nhiều request LLM (gọi tool rồi viết báo cáo) nhưng tính là một lời gọi, vì paper coi `G_e` là một khối.
- Đầu vào review còn có mô tả vai trò của cả sáu expert và danh sách tool theo role, vì rubric nhắc tới role khác. Không có `task_id`, vì tên scenario lộ loại bài.
- Mỗi tool call ghi rõ `outcome`. Thao tác ghi thành công trả về `None`, nên thiếu trường này thì reviewer hiểu nhầm là thất bại.
- Khi reviewer yêu cầu sửa, phản hồi đang chờ gửi của artifact đó bị hủy.
- Hết ngân sách thì kết thúc mà không gửi phản hồi, như harness cũ. Log ghi `undelivered_reply_at_end` nếu lúc đó còn phản hồi chưa gửi.
- Reviewer trả sai định dạng thì được thử lại một lần, sau đó kết thúc với `review_error`. Không bao giờ coi lỗi là accept.

## Chạy

```powershell
python -m routerlab.cli toolsandbox preflight --config configs/toolsandbox/litemas_jev114.yaml
python -m routerlab.cli toolsandbox run --config configs/toolsandbox/litemas_jev114.yaml --run-id <RUN_ID>
```

Để thay decision model, sửa `router_model` (điều phối) và `litemas.screener_model` (sàng lọc) trong một bản sao của config. Hai chỗ độc lập: chỉ đổi `router_model` khi muốn đo riêng năng lực điều phối. Dùng được mọi model trong registry của [decision_models.py](../src/routerlab/decision_models.py). Router sinh JSON (`router: model`) chưa được hỗ trợ.

## Log

`public_trace.jsonl` ghi mọi sự kiện theo thứ tự với `kind` là `route`, `expert`, `screen`, `review` hoặc `repair`, kèm xác suất, phiên bản artifact, hash state và model thực trả lời. Trường `litemas` tóm tắt mỗi task: số lượt từng loại, tỉ lệ escalate, số lần bị yêu cầu sửa sau khi tool đã thực thi (không tính lời gọi bị harness từ chối), expert đầu tiên. `usage` tách token theo `router_`, `screener_`, `reviewer_`, `expert_`, `repair_` và `user_simulator_`.
