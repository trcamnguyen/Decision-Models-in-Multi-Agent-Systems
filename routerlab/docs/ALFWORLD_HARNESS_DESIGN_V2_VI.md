# Thiết kế ALFWorld trong giao thức thực nghiệm chung

> **Bản lưu lịch sử.** Cấu hình và trạng thái triển khai pilot hiện hành được ghi tại [thiết kế ALFWorld v4](ALFWORLD_DESIGN_V4_CURRENT_VI.md). Các nhận định “chưa cài adapter” và backbone chưa chốt bên dưới đã cũ.

**Trạng thái:** đặc tả đề xuất v2, ngày 14/12/2026; chưa cài adapter, chưa chạy ALFWorld thật. Các thông số pilot phải chốt trên tập dev rồi mới coi là protocol chính thức. Tài liệu này bổ sung, không thay thế, bản [`ALFWORLD_HARNESS_DESIGN_V1_VI.md`](ALFWORLD_HARNESS_DESIGN_V1_VI.md).

## 1. Nguồn và mức độ ràng buộc

- Repo teammate `trcamnguyen/Decision-Models-in-Multi-Agent-Systems` tại commit `373c2ad22a2a3ebc9229242ea2db82cf484afa69` có `SLM_MAS_PILOT_V0_LAYA_TD.md` (19/11/2026), ba PDF và `.gitignore`. File Markdown tự xác định là **pilot MBPP+**, chưa phải protocol chung đã chốt cho khóa luận. Chỉ kế thừa vòng `router → worker → feedback → state`, phân quyền public/private, logging và tính cố định của worker khi so router; không chép pool ba role hoặc sáu dispatch của MBPP+ sang ALFWorld.
- `khung-thuc-nghiem-chung.md` do nhóm gửi (10/12/2026) là đề xuất khung xuyên ba miền: C1–C7 được ghi *đã chốt*, M1–M11/H1–H6 ghi *chưa chốt*. Phần n=4, schema lõi, renderer, options và ngân sách trong tài liệu này tuân theo **khuyến nghị đang chờ freeze**, không tuyên bố đã được nhóm phê duyệt.
- Puppeteer, phụ lục A.4, dùng ALFWorld với chuỗi tối đa 50, một trajectory, một lệnh môi trường mỗi bước và mono GPT-4o-mini. Đây là tham khảo tính tương tác tuần tự, **không phải** bằng chứng cho pool bốn role, K=5 hay R=16 ở đây.
- ALFWorld gốc có `AlfredTWEnv`, các split `train`, `valid_seen`, `valid_unseen` và sáu task type. `configs/base_config.yaml` đặt `max_nb_steps_per_episode: 50` ở cả nhánh `dagger.training` và `rl.training`; phải xác minh limit hiệu lực ở runtime đã pin.

## 2. Câu hỏi nghiên cứu và đơn vị so sánh

Trong **cùng một miền** và cùng một freeze, thay duy nhất `RouterPolicy.select`. Các router (Laya-TD, Jev, LLM router, luật, fixed, masked-random) nhận đúng cùng view, danh mục role, mask, thứ tự options, ngân sách và executor pool; role prompts, checkpoint, dữ liệu, feedback và evaluator đều bất biến. `single_agent` là baseline **cấp hệ thống**, không được gọi là chỉ thay router vì nó thay pool/interface. Không gộp tỷ lệ thắng của các miền thành một kết luận về router khi task và checker khác nhau.

Primary outcome là tỷ lệ `won` trên các game được chọn, tính từ trạng thái cuối; báo riêng độ dài trajectory, router turns, lệnh môi trường, chi phí và latency. `done` là terminal flag để dừng vòng lặp, không đồng nhất với `won`. Dùng thêm metric tiến triển quan sát được, tỷ lệ lỗi parse/no-op, hồi phục sau stall và tỷ lệ hết từng ngân sách. Không định nghĩa routing accuracy nếu không có nhãn hành động đúng độc lập.

## 3. Dataset và runtime

1. Chỉ TextWorld `AlfredTWEnv`, `batch_size=1`; không ghép kết quả THOR/ảnh. Pin ALFWorld source revision, TextWorld và các dependency, logic/grammar, bộ game `json_2.1.1`, config, prompt, renderer và tokenizer. Dùng `domain_randomization=false`, `goal_desc_human_anns_prob=0`. Thiết lập `training_method=dagger` nếu phù hợp API đã smoke; đảm bảo expert không được bật cho evaluation.
2. Census các game thật mà `collect_game_files` chấp nhận, xuất manifest `{episode_id, split, task_type, relative_gamefile, sha256}`. Không hard-code số lượng game theo một paper khác. Kiểm tra gamefile đã chọn trùng `extra.gamefile` sau reset. Tạo môi trường mới cho từng game, đóng trong `finally`; không reset môi trường khi đổi role.
3. Dùng một subset `valid_seen` cố định làm **dev**, phân tầng sáu task type, để kiểm tra K/R/prompt/handoff và lỗi hạ tầng. Phần `valid_seen` còn lại là seen holdout; toàn bộ `valid_unseen` là unseen holdout. Nếu muốn báo official toàn bộ valid_seen, chuyển quá trình chọn hyperparameter sang train rồi chạy lại nguyên valid_seen. Không xem log holdout để sửa protocol rồi vẫn gọi đó là held-out.
4. Bảng lựa chọn game và tập đánh giá phải đóng băng trước các router. Phân tích cặp dựa trên cùng `episode_id`, không loại game thất bại chỉ vì khó; tách game hỏng hạ tầng thành `NA` có nguyên nhân, không mã hóa thành model-fail.

## 4. Hai cấp thời gian và vòng lặp

- `r`: số role dispatch/router turns; `e`: số `env.step`. Role chỉ phân tích tiêu thụ `r`, token, thời gian, nhưng không tiêu thụ `e`. `STOP` tiêu thụ một router decision riêng; không tự gọi thêm một worker. Đầu ra lỗi cũng tiêu thụ lượt đã cấp; không retry ngầm.
- `E`: trần lệnh môi trường; pilot **E=50** khớp default config gốc và độ dài chain Puppeteer nhưng phải đo limit runtime. `K`: tối đa lệnh **được đề xuất** bởi một lượt `act`; pilot **K=5**, chốt trên dev. Mỗi đề xuất được tạo sau quan sát vừa trả về, không phát ra batch lệnh mù. Lệnh invalid tiêu thụ proposal budget nhưng không gọi `env.step`, ghi `invalid_proposal` riêng; đề xuất lại cũng tính vào K.
- `R`: trần role dispatch cho ALFWorld; **R=16 chỉ là phương án pilot v1**, chưa thỏa yêu cầu H2 về *một luật suy trần router chung ba dataset*. Trước khi main run, nhóm phải ghi chính xác hàm `R=f(E,K,domain_budget)` và áp dụng cho cả MBPP+/ToolMisuseBench/ALFWorld hoặc ghi rõ một protocol deviation kèm rerun tương ứng. Không tự coi 16 là thông số đã thống nhất. Runner cần khai báo R bằng config dù công thức chưa chốt, không hard-code trong source.
- Một `act` option dừng ở `done`, K proposals, agent `YIELD` sau subgoal, hai proposal invalid/no-op liên tiếp, hết E/deadline hoặc lỗi môi trường. `YIELD` là control nội bộ. Nếu xảy ra timeout sau lời gọi `env.step` có hiệu lực chưa rõ, dừng `environment_error`, không phát lại mutating action.
- Sau option, adapter tạo artifact tóm tắt **bằng luật từ lệnh/observation** và worker report có provenance; các phát biểu suy luận của worker là claim, không nâng thành fact. Router tiếp tục trên state mới, có quyền chọn lại cùng role, chuyển role, hoặc STOP. Khi `done=true` dừng ngay, không đòi router STOP. Hết R/E cũng dừng và chấm trạng thái cuối nếu còn xác định được.

```mermaid
flowchart TD
    A["Reset game"] --> B["Canonical state + view"]
    B --> C["Router chọn role hoặc STOP"]
    C -->|"act/analyze"| D["Worker option, tối đa K proposals"]
    D --> E["Quan sát và ledger công khai"]
    E --> B
    C -->|"STOP"| F["Final scorer"]
    E -->|"done / hết budget"| F
```

## 5. Pool cố định 4 role + STOP

Đây là một pool **đề xuất** theo bốn slot của khung nhóm. Cùng backbone/checkpoint, decoding và agent-view policy cho cả bốn; prompt và quyền lệnh khác theo role, cố định giữa router. Executor có state được dựng lại theo mỗi dispatch; không có bí mật mang qua phiên dưới dạng chat riêng không được log.

| ID, loại | Trách nhiệm và quyền | Artifact kiểm chứng được | Điều kiện khả dụng tối thiểu |
|---|---|---|---|
| `explorer`, `act` | Tìm vật, dụng cụ, đích; điều hướng, `open`, `look`, `inventory`, `examine` nếu các lệnh tương ứng thực sự admissible. Không lấy/biến đổi/đặt vật. | Object ledger `{entity_id, receptacle_id, location, observation_ref, env_step}`; vùng đã xem và còn nghi vấn. | `E>0`, `R>0`, env chưa done. |
| `operator`, `act` | Lấy vật, clean/heat/cool, use/light, đặt vật. **Được dùng các lệnh điều hướng/quan sát phụ trợ** để hoàn thành subgoal tự nhiên, không buộc chuyển sang explorer cho từng `go to`. | Lệnh thực, observation, inventory, các milestone có chứng cứ; báo `YIELD` hoặc blocker. | `E>0`, `R>0`, env chưa done; không mask chỉ vì object chưa biết. |
| `subgoal_planner`, `analyze` | Chuyển goal và bằng chứng công khai thành thứ tự subgoal, precondition và điều kiện quan sát được; phát hiện kế hoạch cũ stale. Không dùng env. | `{subgoal, prerequisites, evidence_refs, unknowns, state_version}`. | `R>0`, env chưa done. |
| `grounding_diagnostician`, `verify` | Kiểm tra tính nhất quán **của bằng chứng công khai** về inventory, vật đã thấy và milestone; so lệnh lỗi/lặp/no-op với quan sát, đưa một giả thuyết và phép thử/hướng sửa. Không dùng env, không xem `won`; phán đoán của role này không phải kết quả chấm cuối. | `{checked_claims, failure_kind, evidence_refs, correction, next_test, state_version}`. | `R>0`, đã có ít nhất một worker outcome/issue công khai. |

`STOP` luôn nằm trong action space khi router còn được gọi; runner không chặn STOP vì chưa tìm được vật hay chưa có bằng chứng thắng. Mask chỉ theo **precondition cơ học** công bố trong role card; không ép `planner → explorer → operator` và không ép diagnostician sau lỗi. Danh mục render luôn đủ bốn role theo thứ tự cố định, có `available`, `role ∈ {act, analyze, verify}`. Nhãn `verify` ở đây chỉ là **kiểm tra tính nhất quán của claim với public trace**; ALFWorld không có public verifier độc lập như Lean compiler. Nếu cần kiểm tra qua observation mới, phải tính `env.step` vào E và định nghĩa phiên bản role khác; tuyệt đối không dùng `won` làm công cụ của worker.

Pool hai role `{explorer, operator}` là **ablation**, không trộn với so sánh router chính. Lý do thử bốn role: AutoGen gợi ý grounding giúp thoát vòng lặp; CoEx gợi ý subgoal/belief state; paper equal-cost cảnh báo planner/critic dư thừa. Nếu planner/diagnostician hiếm đổi hành động hoặc chỉ làm tăng cost, kết luận là gộp/bỏ role trong phiên bản mới, không sửa pool giữa các router của một freeze.

## 6. State, handoff, chống rò rỉ

`CanonicalState_v1`: lõi chung `goal`, `step{t,max}`, `resources{env_steps_left,router_turns_left}`, `last_action{agent,status,kind,env_actions,summary}`, `feedback|null`, `history` (N=5, **một bản ghi/role dispatch**), `counters`, `agents` (bốn card đủ + available); phần riêng là `artifact` và `domain`. `status∈{ok,fail,noop,invalid}`. `kind` do ALFWorld adapter khai báo và tính từ evidence công khai, ví dụ `found_object`, `picked_up`, `processed`, `placed`, `repeated_command`, `invalid_command`, `model_parse_error`; không gán `won` hoặc `task_success` ở tầng router. `feedback` cho phép null, không cần giả public test. Các phát biểu “found” phải có nguyên văn quan sát/địa chỉ bước; không suy từ câu do LLM tự nói.

Renderer chung: JSON minified cho lõi theo thứ tự khóa cố định; các khối `ARTIFACT`/`OBSERVATION` có delimiter và marker cắt chuẩn. Mọi router thấy **cùng chuỗi input**, ≤1024 token tính bằng tokenizer Laya bao gồm question/options/head; không cấp raw `admissible_commands` dài cho router. Bảo vệ goal, budget, last outcome, mask, status/counters; cắt artifact/observation cũ theo luật, ghi từng `truncated_fields`, count/hash. Nếu lõi vẫn không vừa, `input_overflow`, không âm thầm cắt field bắt buộc. Worker thấy agent-view phong phú hơn, gồm admissible list nguyên vẹn từng env step, observation hiện tại, ledger và artifacts có provenance; cùng public state + role phải dựng ra cùng input bytes bất kể router.

Public allowlist: task/goal từ lời mô tả, text observation, `admissible_commands`, lệnh thực đã gửi, feedback, inventory quan sát và `done`. Private denylist: `won`, scores/reward, gamefile path, `traj_data.json`, facts/PDDL/ground truth, expert plan, evaluator report. Không forward nguyên `infos` vì API gốc yêu cầu `won=True`, `extras=["gamefile"]` và có thể có `expert_plan` trong một số cấu hình. Cần chọn rõ chính sách `done`: công khai terminal flag để dừng, nhưng không dùng nó suy ra thắng; ghi nguy cơ `done` tiết lộ tiến triển trong luận văn.

Handoff ghi `{object_id, place_id, receptacle_state, last_seen_env_step, source_observation_ref}` và trạng thái `stale` sau hành động liên quan; planner/diagnostician ghi `{based_on_state_version, evidence_refs}`. Không xóa thông tin cũ khỏi ledger, nhưng nhãn cũ không được xem là tình trạng hiện tại. Mọi action string phải kiểm tra exact membership trong `admissible_commands` hiện thời trước `env.step`.

## 7. Baselines, ngân sách công bằng và chỉ số

| Điều kiện | So sánh hợp lệ |
|---|---|
| Laya, Jev, generative LLM router, fixed, rule, masked-random | Thay đúng `RouterPolicy.select`, cùng 4 role, mask, order, E/K/R, worker, prompt, view và game IDs. Fixed có thể lặp/skip theo rule công khai nhưng không đọc `won`. |
| Generalist single-agent | Hệ thống đối chứng với cùng E, task, backbone và deadline; công bố rõ mô hình được gọi mấy lần và context/hành động có khác không. Không gọi đây là phép so cô lập router. |
| Two-role ablation | Cùng backbone/game/E/K và rule về router-turns được công bố; là thí nghiệm khác vì action space thay đổi. |
| K=1 ablation | Hữu ích để hiểu granularity gần Puppeteer, nhưng R và chi phí router đổi; không gộp số vào main K=5. |

So sánh success theo **đường cong budget**: env steps, tổng model calls, token router/worker, latency warm, cùng một ngưỡng chi phí khi có thể. Báo `role_influence`: trên subset dev, kiểm tra xem artifact của planner/diagnostician có làm operator chọn hành động khác trên cùng state; counterfactual chỉ dùng phân tích, không chọn best-of-n vào main. Báo phân bố `explorer→operator`, `operator→explorer`, `operator→diagnostician→operator`, số route vô ích, percentage `STOP` sai, `won` theo sáu task type, seen/unseen, tỉ lệ chạm K/R/E. Nếu R thấp làm agent chưa có đủ env steps để hoàn thành, đó là failure của budget/protocol phải nêu rõ.

Một ví dụ đúng semantics: goal “put a clean mug in cabinet”; explorer thấy `mug 1` ở `countertop 2` và ghi observation ref; operator lấy, làm sạch, đặt; nếu lệnh clean trả `Nothing happens`, diagnostician tạo giả thuyết có evidence và router có thể quay về explorer để tìm đúng sink. Không cho diagnostician nhìn checker `won` để tuyên bố đã hoàn tất.

## 8. Logging và acceptance gate

- `run.json`: commit, nguồn teammate, source/prompt/view/adapter/tokenizer/model revisions, manifest SHA, effective E/K/R, seed, config và hardware/provider.
- `router_steps.jsonl`: exact rendered view + hash, mask/options/order, raw/effective choice, probabilities hoặc null, truncation, router tokens/latency, outcome của option và quyền trả về.
- `env_actions.jsonl`: proposal, admissibility tại bước ấy, dispatched boolean, observation, `done`, trước/sau env counter, parse/invalid/noop và elapsed time. Chấm `won` chỉ trong phần kết quả private; không xuất qua context builder.
- `episodes.jsonl`: termination enum `stop|max_steps|env_done|budget_exhausted|timeout|router_error|environment_error`, final `won`/score hoặc NA, E/R và total tokens/calls/latency, failure flags. Chấm final một lần từ state hiện hành; không reset/replay để cải thiện kết quả.

Acceptance gates trước main: (1) fake adapter ALFWorld với observation dài, invalid, no-op, env-done, timeout chạy qua **schema/renderer/mask/log chung** và giữ lõi 1024 token; (2) game train thật từ cả sáu task type khi có data/runtime, reset đúng game, một admissible action, `done` khác `won`, expert không lộ; (3) same-state same-role → same worker-view/hash bất kể router, và sentinel private không xuất hiện trong model payload; (4) cùng manifest cho mọi policy; (5) freeze R rule, K, prompt và model; mọi thay đổi sau freeze tạo version/run mới và chạy lại tất cả policy liên quan.

## 9. Hạng mục nhóm cần chốt trước main

| Hạng mục | Đề xuất cần xác nhận bằng dev/test tích hợp | Ảnh hưởng nếu đổi |
|---|---|---|
| H1: option length | K=5, early yield khi subgoal đạt hoặc 2 lỗi/no-op liên tiếp | Thay granularity và số lần router có cơ hội can thiệp. |
| H2: router cap | R=16 **pilot**, phải thay bằng rule chung ba miền hoặc công bố deviation và rerun | Thay khả năng giải task/chi phí; không thể trộn run R khác. |
| Role pool | 4 role như mục 5, không cấp checker `won` | Thay action space và bản chất dynamic routing. |
| Worker backbone | Cùng checkpoint frozen phù hợp ALFWorld; pin provider/decoding trước pilot. Qwen2.5-Coder-7B của pilot MBPP không tự động là lựa chọn tốt nhất cho ALFWorld. | Thay năng lực executor, không còn là so router thuần. |
| Simulator/runtime | Data version, TextWorld, game selection/reset, actual max env steps | Có thể làm sai denominator hoặc lộ private state. |

## Nguồn đối chiếu

- Repo teammate, pilot v0: https://github.com/trcamnguyen/Decision-Models-in-Multi-Agent-Systems/blob/373c2ad22a2a3ebc9229242ea2db82cf484afa69/SLM_MAS_PILOT_V0_LAYA_TD.md
- `khung-thuc-nghiem-chung.md`, file nhóm gửi ngày 10/12/2026 (đính kèm trong cuộc trao đổi).
- Puppeteer, NeurIPS 2025, phụ lục A.4: https://proceedings.neurips.cc/paper_files/paper/2025/file/f1320d2e2842169c6fc89dcbd80e94d0-Paper-Conference.pdf
- ALFWorld source/config: https://github.com/alfworld/alfworld/blob/master/alfworld/agents/environment/alfred_tw_env.py ; https://github.com/alfworld/alfworld/blob/master/configs/base_config.yaml
- AutoGen ALFChat: https://arxiv.org/pdf/2308.08155
- CoEx: https://aclanthology.org/2025.findings-emnlp.1179.pdf
- Information bottleneck study: https://arxiv.org/html/2607.16133v2
- Cyclic subtask graph study: https://arxiv.org/html/2604.22820v2
- Equal inference cost study: https://arxiv.org/abs/2609.04217
