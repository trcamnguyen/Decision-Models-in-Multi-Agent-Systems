# Thiết kế ALFWorld v4 — giao thức pilot đang triển khai

**Cập nhật 15/12/2026.** Tài liệu này là bản tham chiếu hiện hành cho pilot `single` và `jev`. [Harness v2](ALFWORLD_HARNESS_DESIGN_V2_VI.md) giải thích cơ sở thiết kế và ranh giới dữ liệu; [pool v3](ALFWORLD_AGENT_POOL_V3_SCIENCEWORLD_LESSONS_VI.md) giải thích giả thuyết vai trò. Các câu “chưa triển khai” và đề xuất Qwen3-8B trong hai bản cũ là lịch sử, không mô tả cấu hình đang chạy. Bản này đối chiếu với `src/routerlab/alfworld/` và `configs/alfworld/pilot40_{single,jev}.yaml`; nếu thay code/config sau ngày này, cần cập nhật lại giao thức.

## 1. Câu hỏi và đơn vị so sánh

Trên cùng 40 game ALFWorld TextWorld, so tỷ lệ hoàn thành của **JEV chọn role theo trạng thái** với **single generalist**. Đây là so sánh hai hệ thống: JEV có router và pool, single không có router. Không diễn giải chênh lệch là tác dụng thuần của decision model; để so các router với nhau, phải giữ cùng pool, worker, view, manifest và budget. Báo kết quả theo từng game và sáu task type, số lệnh môi trường, dispatch, model calls, token, thời gian và nguyên nhân kết thúc.

`valid_seen` có 140 game khả dụng theo collector tại lần chạy hiện tại; manifest pilot cố định chọn 40 game từ split này, seed 42, phân tầng sáu task type, lưu đường dẫn tương đối và SHA-256 của từng `game.tw-pddl`. Pilot này là tập phát triển; không được gọi là kết quả khái quát hóa `valid_unseen`. Muốn công bố đánh giá trên cả `valid_seen`, cần chọn prompt/budget trên `train` hoặc tập dev tách biệt trước khi đánh giá lại. Dùng cùng manifest và thứ tự game cho hai policy.

## 2. Runtime và luồng dữ liệu

- Chạy `AlfredTWEnv` bản TextWorld trong Linux container, Python 3.12, `json_2.1.1/valid_seen`, batch 1. Mỗi game tạo môi trường riêng, reset đúng gamefile đã chọn và đóng môi trường khi xong. `ALFWORLD_DATA` trỏ tới dữ liệu game trong container.
- Adapter chỉ đưa `observation` và `admissible_commands` cho worker. `won` lấy từ simulator được giữ riêng để chấm cuối; không chuyển toàn bộ `infos`, gamefile, PDDL, expert plan hoặc score vào model. `done` kết thúc episode, không được đồng nhất với `won`.
- Một lệnh môi trường được gửi khi output JSON hợp lệ, action khớp **chính xác** một lệnh admissible hiện tại và phù hợp quyền của role. Mỗi lệnh được quyết định sau quan sát mới. Đề xuất không hợp lệ được ghi log nhưng không gọi `env.step`.
- Router thấy goal, observation rút gọn, tối đa ba action gần nhất, advice gần nhất, role cards, mask và budget. Code hiện dùng giới hạn **3.500 byte JSON** rồi cắt observation/history hoặc báo overflow; **chưa kiểm tra đúng 1.024 token bằng tokenizer** như đề xuất trong v2/v3. Worker thấy admissible list, tối đa sáu action gần nhất, ledger rút gọn và tối đa hai advice gần nhất. Ledger hiện ghi tham chiếu action/step, chưa có schema vị trí vật thể có provenance đầy đủ như v2/v3.

```mermaid
flowchart TD
    A["Reset game"] --> B["Public state"]
    B --> C["JEV chọn role hoặc STOP"]
    C --> D["Worker phân tích hoặc làm tối đa K lệnh"]
    D --> E["Quan sát và log"]
    E --> B
    C --> F["Chấm won riêng"]
    E -->|"done hoặc hết budget"| F
```

Single đi từ public state tới worker generalist và lặp lại sau mỗi đề xuất; không có lựa chọn role ở C.

## 3. Pool và backbone

| Thành phần | Quyền và đầu ra hiện tại | Backbone |
|---|---|---|
| `explorer` | Đi, mở, nhìn, xem inventory/examine để tìm ID; không thao tác vật. JSON `action` hoặc `yield`. | `qwen/qwen3.5-9b` |
| `operator` | Nhặt, xử lý, sử dụng, đặt; có thể tự đi/mở/nhìn khi cần. JSON `action` hoặc `yield`. | Cùng model |
| `subgoal_planner` | Chỉ phân tích goal và quan sát công khai; JSON `advice`, `evidence`; không gửi lệnh môi trường. | Cùng model |
| `grounding_diagnostician` | Đề xuất phép thử khác sau lỗi/lặp công khai; JSON `advice`, `evidence`; không xem `won`, không gửi lệnh môi trường. | Cùng model |
| `STOP` | Lựa chọn của router để kết thúc. | Không gọi worker |
| `single` | Generalist chọn lệnh admissible liên tiếp, không router. | Cùng model |

Model worker hiện được gọi qua OpenRouter `https://openrouter.ai/api/v1`, key từ `OPENROUTER_API_KEY`. Cấu hình có `reasoning.enabled=false`, `thinking=false`, temperature 0, top-p 1, max output 256, context limit 32.768; smoke trên dev cần kiểm tra phản hồi thực tế của provider. JEV dùng typed decision adapter qua provider OpenRouter theo `router_model`, với năm lựa chọn ở bảng trên. Cùng backbone cho worker và single giúp tránh trộn chênh lệch model vào tác dụng của pool; role chuyên môn hóa bằng prompt, quyền và thời điểm gọi, chưa có fine-tune riêng. Đếm chi phí JEV **gồm cả router và worker**.

Mask code hiện tại: explorer/operator khả dụng khi còn lệnh môi trường; planner khi còn lượt router; diagnostician chỉ khi có tín hiệu lỗi hoặc lặp công khai; STOP luôn khả dụng khi còn decision. Không bắt đầu episode bằng planner, không áp workflow cố định. Phân biệt `explorer` và `operator` để có điểm bàn giao khi tìm thấy vật, nhưng operator vẫn có thể điều hướng để tránh đứt mạch thao tác. Hai role phân tích có thể tốn dispatch mà không tạo lệnh môi trường; cần đo xem advice thực sự làm thay đổi hành động và khả năng thoát stall hay không.

## 4. Ngân sách và nghĩa của dispatch

| Tham số | Pilot hiện tại | Cách code sử dụng |
|---|---:|---|
| `max_environment_steps` (E) | 50 | Tổng `env.step` tối đa mỗi game, cho cả single/JEV. |
| `option_length` (K) | 5 | Mỗi lần JEV chọn role hành động, role được thử tối đa 5 đề xuất tuần tự; có thể yield hoặc trả quyền sớm. Single chỉ thử một đề xuất mỗi vòng ngoài. |
| `max_dispatches` (R) | 16 | Trần **quyết định router** của JEV; một lựa chọn role phân tích cũng tốn một dispatch. Quyết định STOP cũng tăng bộ đếm trước khi kết thúc. Single không chịu trần này. |
| `wall_time_seconds` | 900 | Deadline mỗi episode. |

Một dispatch là một lần JEV chọn role/STOP, **không phải** một lệnh ALFWorld hay một lần gọi worker. Một dispatch hành động có thể cần tối đa năm model calls của worker, cộng một call router. Khi chạm R, code kết thúc `dispatch_budget_exhausted`; không tự cấp thêm lượt STOP. Hai đề xuất lỗi/no-op liên tiếp có thể trả quyền về router. Với single, tám đề xuất không hợp lệ tích lũy dẫn tới `invalid_proposals_exhausted`.

R=16 là tham số pilot đã mã hóa trong preflight, **chưa được xác nhận là quy tắc ngân sách chung với các domain khác**. E ngang nhau không có nghĩa chi phí suy luận ngang nhau; báo success cùng model calls/token và phân tích mức chi phí nếu có thể. Việc single không chịu R là một khác biệt giao thức cần nêu khi diễn giải.

## 5. Chạy, lưu vết, chấm điểm

`preflight` kiểm tra runtime, manifest 40 game, E/K/R/deadline, endpoint/key và cấu hình model; nó **không** chứng minh request OpenRouter hay JEV thật sẽ thành công. `run` lưu `run.json` (fingerprint/source/prompt/contract), `manifest.json`, `config.json`, `episodes.jsonl` công khai, `private_eval.jsonl` chứa `won`, cùng `requests`, `decisions`, `actions`, `events`, `errors` riêng cho episode. `--resume` chỉ hợp lệ khi fingerprint và thứ tự game khớp. CLI dừng pilot khi có lỗi hạ tầng/model và không biến `won=null` thành thua thông thường. `compare` ghép cùng episode ID và báo success theo cặp.

Các smoke 1 game được quan sát trong workspace trước khi cập nhật tài liệu:

| Run | Kết thúc | Lệnh môi trường | Dispatch | `won` |
|---|---|---:|---:|---|
| `smoke-single` | `model_or_context_error` tại deadline | 11 | 0 | Không chấm |
| `smoke-single-v2` | `invalid_proposals_exhausted` | 46 | 0 | false |
| `smoke-jev-v2` | `dispatch_budget_exhausted` | 17 | 16 | false |

Đây là các **smoke trên một game**, không phải kết quả pilot 40 hay bằng chứng router hơn/kém single. JEV dùng hết R khi còn E=33 lệnh cho thấy có thể bị giới hạn ở dispatch; single có lệnh không hợp lệ cho thấy cần xem trajectory và định dạng/khả năng chọn action của worker. Cần smoke thành công về request và điều tra các failure mode này trước khi chốt protocol và chạy 40+40. Nếu đổi R, prompt hoặc logic, tạo version mới và chạy lại **cả hai policy** trên cùng game IDs.

## 6. Các khoảng cách giữa thiết kế và implementation

1. Router view chưa thực thi trần 1.024 token bằng tokenizer; hiện là trần byte. Không gọi phép so này là thực thi đầy đủ giao thức view chung cho Laya/JEV trước khi renderer được thống nhất.
2. Handoff hiện là action ledger rút gọn; chưa có bảng object ID, location, stale state và evidence ref như bản thiết kế chi tiết.
3. `won` private đã tách khỏi model view, nhưng các `requests.jsonl` ghi cả message và phản hồi model; cần kiểm tra việc loại credential khỏi log trước khi chia sẻ run.
4. Chưa có kết quả paired 40 game; các kết luận về vai trò, dynamic routing và khả năng khái quát hóa vẫn là giả thuyết.

Lệnh chạy, Docker image và cách cấp `.env` nằm tại [ALFWORLD_RUN_GUIDE_VI.md](ALFWORLD_RUN_GUIDE_VI.md). Không lưu API key trong tài liệu hoặc run được chia sẻ.
