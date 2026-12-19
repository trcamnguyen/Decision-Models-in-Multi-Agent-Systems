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
    R --> E[Expert làm việc: đọc, hỏi, đề xuất lệnh ghi]
    E -->|đề xuất lệnh ghi| S[Giữ lại, chưa chạy. Screener: pass hoặc escalate]
    S -->|pass| X[Chạy lệnh, expert làm tiếp]
    S -->|escalate| V[LLM reviewer: accept hoặc revise]
    V -->|accept| X
    V -->|revise, còn lượt sửa| F[Chính expert đó sửa, nhận phản hồi riêng]
    V -->|revise lần 3 hoặc hết ngân sách| W[Rút lệnh, expert báo cáo tình trạng thật]
    F --> E
    X --> E
    E -->|xong lượt| R
    W --> R
    R -->|STOP| Z[Gửi phản hồi và kết thúc]
```

Từ ngày 19/12/2026, điểm review là lệnh ghi **trước khi chạy**: 7 tool giao dịch (liên hệ, tin nhắn, nhắc hẹn) và 4 tool đổi cài đặt máy. Lượt chỉ đọc, câu hỏi và báo cáo không được review. Trước đó (dev-a đến dev-g) cả lượt được review sau khi tool đã chạy, nên sửa không kịp.

## Quyết định của nhóm

| Mục | Giá trị |
|---|---|
| Expert pool | Pool cap-7. Test so hash với pool tính từ commit `781c4bb` |
| Router và screener | `typesafe/jev-1.14` qua OpenRouter, câu hỏi dạng choice, lấy lựa chọn của model, không đặt ngưỡng |
| Reviewer | `deepseek/deepseek-v4.1-flash-1214` qua OpenRouter, ghim provider DeepInfra, nhiệt độ 0, tắt reasoning. Cùng model với tau2-bench; bên đó ghim Together, provider đang bị cài đặt quyền riêng tư của tài khoản này loại |
| Ngân sách | B = `budget.max_executor_steps` = 12. Mỗi lượt expert, sửa hoặc review tính 1. Vẫn giữ trần 16 tool call mỗi task và 7 mỗi lượt |
| State router | Payload cap-7 cộng `expert_outputs`: đầu ra mọi lượt, kết quả screen và review. Không cắt thêm |
| Lượt đầu | Router chọn, không có STOP |
| Đầu vào screener và reviewer | Giống hệt nhau: hội thoại, rubric, lệnh đang chờ duyệt (`unexecuted_proposal`), các lời gọi đã chạy trong lượt (`turn_so_far`) và đầu ra các lượt trước. Thay mục 10.3 của đặc tả, quyết định ngày 18/12/2026 |
| Rubric | 6 tiêu chí và 1 quy tắc chung, đóng băng ngày 18/12/2026, hash `63fa284a3d3a…`, có test khóa. Screener và reviewer dùng chung |
| Điểm review | Mọi lệnh ghi, trước khi chạy. Nếu model gọi nhiều tool cùng lúc và có lệnh ghi, giữ cả nhóm |
| Sửa | Expert đề xuất tự sửa, tối đa 2 lần cho mỗi lệnh (`max_revisions`), sau đó lệnh bị rút |
| Đưa phản hồi | Khối riêng tư đặt cuối request, theo chế độ `prerequisite` của tau2-bench |

## Khác Algorithm 1

1. Paper chỉ nói có "điểm review được chỉ định"; ở đây đó là lệnh ghi chưa chạy. Lệnh được duyệt thì chạy và expert làm tiếp cùng lượt.
2. Mỗi lệnh chỉ được sửa tối đa 2 lần. Paper không đặt giới hạn riêng ngoài B.
3. Expert đầu do router chọn. Paper đặt sẵn ở bước khởi tạo.
4. `strict_budget: true` kiểm tra ngân sách trước khi sửa, nên không bao giờ vượt B.
5. `stop_guard: true` giữ luật của harness cap-7: nếu router chọn STOP khi chưa có phản hồi hoặc thao tác hoàn tất, harness hỏi lại một lần; STOP lần hai thì kết thúc với `stop_incomplete`. Đặt `false` để STOP kết thúc ngay như paper.

## Lựa chọn khi cài đặt mà paper không nói

- Một lượt expert gồm nhiều request LLM (gọi tool rồi viết báo cáo) nhưng tính là một lời gọi, vì paper coi `G_e` là một khối.
- Đầu vào review còn có mô tả vai trò của cả sáu expert và danh sách tool theo role, vì rubric nhắc tới role khác. Không có `task_id`, vì tên scenario lộ loại bài.
- Mỗi tool call ghi rõ `outcome`. Thao tác ghi thành công trả về `None`, nên thiếu trường này thì reviewer hiểu nhầm là thất bại.
- Lệnh bị trả lại không để lại dấu vết trong lịch sử của expert. Chỉ request sửa kế tiếp có khối phản hồi; các request sau không còn.
- Screener không tính vào ngân sách nên luôn được hỏi. Nếu escalate mà không còn lượt để review thì lệnh không chạy. Không có lệnh nào bị escalate mà chạy khi chưa được accept.
- Lệnh bị harness tự trả lời (trùng lệnh đã thành công, thiếu thông tin nhắc hẹn, sai role) không cần review, vì nó không tới môi trường.
- Nếu router chọn lại đúng expert vừa bị rút lệnh và chưa có gì mới, phản hồi được đưa lại.
- Router thấy mọi lệnh đã đề xuất trong lượt, kèm kết quả screen và review (`proposed_writes`).
- Hết ngân sách thì kết thúc mà không gửi phản hồi, như harness cũ. Log ghi `undelivered_reply_at_end` nếu lúc đó còn phản hồi chưa gửi.
- Reviewer trả sai định dạng thì được thử lại một lần, sau đó kết thúc với `review_error`. Không bao giờ coi lỗi là accept.

## Chạy

```powershell
python -m routerlab.cli toolsandbox preflight --config configs/toolsandbox/litemas_jev114.yaml
python -m routerlab.cli toolsandbox run --config configs/toolsandbox/litemas_jev114.yaml --run-id <RUN_ID>
```

Để thay decision model, sửa `router_model` (điều phối) và `litemas.screener_model` (sàng lọc) trong một bản sao của config. Hai chỗ độc lập: chỉ đổi `router_model` khi muốn đo riêng năng lực điều phối. Dùng được mọi model trong registry của [decision_models.py](../src/routerlab/decision_models.py). Router sinh JSON (`router: model`) chưa được hỗ trợ.

## Log

`public_trace.jsonl` ghi mọi sự kiện theo thứ tự với `kind` là `route`, `expert`, `screen`, `review` hoặc `proposal` (kết cục của một lệnh: `approved`, `returned`, `withdrawn`), kèm xác suất, số thứ tự lượt, hash state và model thực trả lời. Trường `litemas` tóm tắt mỗi task: số lượt từng loại, tỉ lệ escalate, số lệnh ghi được đề xuất, duyệt, rút, số lần expert đề xuất lại y nguyên, expert đầu tiên. `review_stats.py` kiểm tra thêm rằng mọi lệnh ghi đã chạy đều từng được duyệt. `usage` tách token theo `router_`, `screener_`, `reviewer_`, `expert_`, `repair_` và `user_simulator_`.
