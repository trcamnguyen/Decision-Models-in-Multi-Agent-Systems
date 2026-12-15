# Thiết kế harness ALFWorld cho thí nghiệm dynamic routing

Trạng thái: bản thiết kế v1, chưa cài ALFWorld và chưa chạy simulator. Tài liệu này dựa trên `khung-thuc-nghiem-chung.md` của nhóm (10/12/2026), mã `routerlab` hiện tại, paper Puppeteer và mã ALFWorld gốc. Các giá trị K và ngân sách router là đề xuất để hiệu chỉnh trên dev, chưa phải kết quả thực nghiệm.

## 1. Mục tiêu và phạm vi

Đo tác dụng của **router** khi chọn tác tử tiếp theo trong một môi trường nhà ở tương tác. Mỗi policy chạy trên cùng manifest game, cùng bốn tác tử và checkpoint/temperature/prompt tương ứng, cùng trạng thái công khai, cùng giới hạn hành động, cùng cách chấm. Chỉ thay policy chọn tác tử (Laya, Jev, LLM, random, rule, fixed). E1 một tác tử là baseline hệ thống riêng, không dùng để quy mọi chênh lệch cho router.

Chỉ triển khai `AlfredTWEnv` (TextWorld), không trộn với THOR/ảnh. ALFWorld có sáu loại nhiệm vụ: Pick & Place, Examine in Light, Clean & Place, Heat & Place, Cool & Place, Pick Two & Place. Chỉ số chính là tỷ lệ game thắng; số hành động và chi phí là chỉ số hiệu quả.

### Tham khảo Puppeteer, và điểm khác với nghiên cứu này

Phụ lục A.4 của Puppeteer dùng ALFWorld để chứng minh khả năng mở rộng sang tác vụ tương tác: chuỗi tác tử tối đa **50**, **một trajectory**, mỗi bước chỉ có **một hành động admissible**, cấu hình mono GPT-4o-mini. Paper không mô tả một pool bốn vai trò ALFWorld, mask, schema state hay so sánh chi tiết baseline ALFWorld. Không suy diễn chúng từ paper. Thiết kế ở đây dùng ý tưởng orchestrator điều phối theo state, nhưng một lượt router là **một option gồm tối đa K hành động** theo khung nhóm, nên không thể gọi là tái lập nguyên xi Puppeteer. Chạy thêm ablation `K=1, R=50` nếu cần so sánh đơn vị quyết định với paper; cùng policy/pool vẫn là một thí nghiệm khác với Puppeteer.

## 2. Nguồn dữ liệu và lựa chọn game

1. Pin ALFWorld package/source commit, TextWorld version, game data `json_2.1.1`, logic/grammar checksums, Python, config; khóa `domain_randomization=false`, `goal_desc_human_anns_prob=0`, `env.type=AlfredTWEnv`, `batch_size=1`, `training_method=dagger` nhưng **không bật expert** trong evaluation. Dùng TextWorld/ALFWorld official game, không đọc `traj_data.json` trong episode.
2. Census chính các game được `AlfredTWEnv.collect_game_files()` chấp nhận (lọc loại tác vụ, missing game, `solvable`), xuất manifest `{episode_id, split, task_type, relative_gamefile, sha256}`. Không hardcode số lượng 140/134 nếu bản dữ liệu cài khác. ID ổn định từ split + relative path; kiểm tra hash trước khi chơi.
3. Vì teammate dùng `valid_seen` làm dev: dành một tập **dev cố định** trong `valid_seen`, stratify sáu task type, chỉ dùng để chọn K/R/prompt và kiểm tra runtime. Phần `valid_seen` còn lại là held-out seen; **toàn bộ `valid_unseen`** là held-out unseen. Báo riêng ba tập, không quảng bá tỷ lệ seen trên phần holdout như kết quả official full seen. Nếu muốn official full seen, phải tune trên train thay vì valid_seen và đóng băng lại.
4. Để chạy đúng một `episode_id`, tạo một env mới với `game_files=[path trong manifest]` trước `init_env(1)`, hoặc đăng ký đúng một game qua API TextWorld mà ALFWorld dùng. Sau `reset`, assert `info['extra.gamefile'][0]` trùng game yêu cầu; không dựa vào thứ tự reset của gym. Đóng env trong `finally`; không replay một game lỗi hạ tầng như kết quả thành công.

## 3. Hai đồng hồ và giao thức vòng lặp

`r` là số lần chọn tác tử; `e` là số lệnh đã gửi tới môi trường. `analyze` không tăng `e`, nhưng vẫn tăng `r` và dùng token. `STOP` tốn một quyết định router. Thiết lập thử nghiệm ban đầu: `E=50` theo giới hạn mặc định trong config ALFWorld và phụ lục Puppeteer; `K=5` lệnh tối đa một lần gọi tác tử; `R=16` lượt tác tử/decision tối đa (phải chốt trên dev và thống nhất mọi router). `R` là **trần riêng của miền** được khai báo trong manifest/config; luật chung là `router_turns <= R`, `env_steps <= E`, `env_steps_in_turn <= K`. Khung chung của MBPP+ vẫn cùng giao diện hai đồng hồ với `K=1`; không ép cùng giá trị R ở các miền vì thời lượng nhiệm vụ khác nhau. Với R=16, sau nhiều lượt analyze hoặc yield sớm, có thể cạn router budget trước 50 lệnh: đây là tín hiệu cần báo, không tự thêm lượt.

```text
reset đúng game -> public observation, hidden outcome
  -> adapter tạo CanonicalState v1 -> renderer 1024 token (tokenizer Laya)
  -> router chọn {planner, explorer, operator, recovery, STOP} có mask
  -> một tác tử nhận agent view được dựng bằng luật từ state hiện tại
  -> tối đa K lần: sinh đúng một lệnh, kiểm tra lệnh, env.step([command]), cập nhật ledger
  -> yield với báo cáo có cấu trúc -> router chọn tiếp, hoặc env done/budget/timeout
  -> ghi kết quả gốc từ state/infos cuối, chỉ một lần, không reset/replay để chấm
```

Kết thúc option khi: (a) `done`, (b) đạt K, (c) tác tử chủ động `YIELD` sau khi đạt mục tiêu con, (d) hai lệnh liên tiếp không làm đổi observation hoặc lỗi hợp đồng, (e) ngân sách/deadline. `YIELD` là tín hiệu nội bộ, **không gửi tới TextWorld**. Trả quyền sau lỗi có thể giúp router phục hồi; hai lỗi liên tiếp là luật cố định, không phụ thuộc router. Mỗi lệnh chỉ được gửi một lần; timeout sau khi gửi có trạng thái transition không biết thì kết thúc `environment_error`, không retry lệnh. Không reset môi trường khi chuyển tác tử.

Không gửi nhiều lệnh trong một response LLM. Tác tử được gọi lại sau **từng** observation trong option, để từng quyết định dựa trên feedback mới. Tất cả lệnh, kể cả `look`/`inventory` nếu gửi tới env, tính vào E. Command không thuộc `admissible_commands` được ghi `invalid` và tốn một lượt tác tử nội bộ nhưng **không gọi env.step**; đếm riêng `invalid_proposal`, không trừ E. Cần pin chính sách này cho mọi router. `done` và `won` là hai trường khác: `done` dừng episode, `won` là nhãn thắng gốc. Nếu timeout TextWorld dẫn tới `done=true`, vẫn có thể `won=false`.

Để lệnh invalid không tạo vòng lặp miễn phí, giới hạn **tối đa K lần sinh lệnh trong option**, dù lệnh có được gửi vào simulator hay không; tối đa hai lần sinh lỗi liên tiếp thì yield. Log cả `model_proposals` và `environment_steps` để thấy rõ chi phí parser và hành động.

## 4. Pool tác tử cố định (4 + STOP)

| ID / role | Quyền và trách nhiệm | Đầu ra; điều kiện availability |
|---|---|---|
| `planner` / analyze | Đọc goal, ledger khám phá, inventory/observation và đề xuất subgoal, phụ thuộc, địa điểm nên kiểm tra. Không gọi env. | `plan` giới hạn độ dài, tham chiếu evidence; available khi còn router turn. |
| `explorer` / act | Di chuyển, mở/quan sát receptacle, tìm vật. Thấy các lệnh admissible, chọn tối đa K lệnh, yield khi tìm thấy mục tiêu hoặc bế tắc. | `commands[]`, `finding`; available khi `env_steps_left>0`. |
| `operator` / act | Nhặt, biến đổi (clean/heat/cool/light) và đặt vật; có thể di chuyển nếu cần. | `commands[]`, `subgoal_result`; available khi `env_steps_left>0`, không mask chỉ vì chưa biết vị trí vật. |
| `recovery` / verify | Kiểm tra evidence đã có, đối chiếu goal và hành động thất bại, đề nghị bước cứu vãn. Không có oracle `won`, expert plan hay quyền riêng để bước env. | `diagnosis`, `next_subgoal`; available khi đã có ít nhất một lượt tác tử trước đó. |

Mọi tác tử dùng **cùng backbone/checkpoint, temperature=0**, nhưng prompt và quyền khác nhau như bảng; prompt cố định giữa các router. `recovery` là kiểm tra trạng thái công khai, không tự xác nhận hoàn thành. Chỉ simulator chấm. Catalog router có thứ tự cố định, cờ `available` và mô tả đồng dạng; mask bằng precondition khai báo. Tránh chỉ định `planner` bắt buộc ở đầu, `recovery` bắt buộc sau lỗi, hay tự động `operator` sau `planner`.

## 5. Public state, private state, và đầu vào mô hình

CanonicalState có `schema_version`, `goal`, `step{t,max}`, `resources{env_steps_left,router_turns_left}`, `last_action{agent,status,kind,env_actions,summary}`, `feedback` (null khi chưa có; không chứa reward/won), `history` N=5 **mỗi mục một router turn**, `counters`, `agents` đầy đủ/thứ tự cố định, `artifact` (plan/finding có provenance), `domain` (task type, quan sát hiện tại, các vị trí/vật đã thấy, inventory công khai, command counts). Dùng rule để tạo state; hash bản render router trước khi gọi policy.

Agent view tách riêng: goal, recent observations, ledger khám phá không mất dữ liệu cũ, artifact mới và còn hiệu lực, `admissible_commands` **nguyên danh sách** ở mỗi env step. Không để router thấy danh sách lệnh đầy đủ nếu 1024 token khiến các role bị cắt; router chỉ cần count, nhóm verb, vài lệnh chứng cứ theo quy tắc cố định. Cùng một state thì agent view cho cùng role giống nhau bất kể router. Log hash của agent view và `delivered_refs` để kiểm tra handoff.

Chỉ public: text observation, goal được đọc từ initial observation, lệnh admissible, hành động đã thực hiện, phản hồi text và `done`. Private: `scores`, `won`/reward, gamefile path, `traj_data.json`, facts/PDDL, `expert_plan`, ground truth và đánh giá cuối. Mã ALFWorld evaluation yêu cầu `won` và có thể cung cấp gamefile; lọc theo **allowlist**, tuyệt đối không forward nguyên `infos`. Trong bài viết mô tả `done` là tín hiệu terminal được công khai theo khung nhóm; không suy `won` từ `done`.

Renderer dùng JSON lõi minified, thứ tự khóa cố định, sau đó `ARTIFACT` và `OBSERVATION` có delimiter. Trần 1024 token của tokenizer Laya: lõi (đặc biệt goal, step, resources, last_action, mask, counters) được bảo vệ; cắt artifact/observation cũ theo luật, không cắt goal hoặc last outcome. Nếu lõi tự vượt ngân sách, rút ngắn `msg` theo luật, không cắt field định danh. Log `truncated_fields`, input tokens và view hash. Không dùng LLM để tóm tắt episode.

`status ∈ {ok,fail,noop,invalid}`; `kind` miền ALFWorld như `found_target`, `picked_up`, `transformed`, `placed`, `repeated_command`, `no_observable_change`, `invalid_command`, `model_parse_error`. Đây là nhãn **dựa trên observation/command hoặc self-report có nguồn**, không suy đoán world state kín. `no_progress_streak` dựa vào ledger/observation trùng; không coi khác biệt text bất kỳ là tiến triển nhiệm vụ. Ngăn message cũ dẫn đường sai bằng `evidence_env_step` và dấu stale theo state version.

Ví dụ router core (rút gọn; không phải schema đầy đủ):

```json
{"schema_version":"alfworld-state-v1","goal":"put a clean mug in cabinet","step":{"t":4,"max":16},"resources":{"env_steps_left":38,"router_turns_left":12},"last_action":{"agent":"explorer","status":"ok","kind":"found_target","env_actions":3,"summary":"mug 1 at countertop 2"},"feedback":null,"history":[{"agent":"explorer","kind":"found_target","env_actions":3}],"counters":{"planner":1,"explorer":2,"operator":1,"recovery":0,"no_progress_streak":0},"agents":[{"id":"planner","role":"analyze","available":true},{"id":"explorer","role":"act","available":true},{"id":"operator","role":"act","available":true},{"id":"recovery","role":"verify","available":true}],"domain":{"task_type":"pick_clean_then_place_in_recep","location":"countertop 2"}}
```

## 6. Adapter và file cài đặt dự kiến

Không nhét ALFWorld vào `protocol_v6.py` vốn chứa code/MBPP. Dùng `DecisionContract` và transport model chung sau khi kiểm tra khả năng cung cấp cùng text, probability cho 5 lựa chọn, và mask. Các module mới ở `routerlab/src/routerlab/alfworld/`: `dataset.py` (census/manifest), `environment.py` (process riêng, reset pinned game, step và allowlist), `state.py` (canonical state/renderer), `prompts.py` (4 role), `parsing.py` (JSON action/yield), `workflow.py` (hai đồng hồ), `policies.py` (E1/E2/E3), `runlog.py` (append-only), `cli.py` (preflight/run/audit). Thêm optional extra `alfworld` trong `pyproject.toml` với version đã được smoke test, không tự chọn một version chưa kiểm tra. Không sửa ScienceWorld/MBPP/ToolSandbox để tạo shared abstraction giả; shared protocol v1 cần được kiểm chứng với adapter giả trước khi chuyển MBPP+.

`EnvironmentAdapter.reset(spec) -> PublicSnapshot`; `step(command) -> {observation, admissible_commands, done, private_result}`; `final_result() -> {won, score, steps}`. `ExecutorOption.run(role, state, K, deadline) -> {env_actions[], status, kind, artifact, usage, yield_reason}`. `RouterPolicy.select(rendered_view, mask) -> {choice, probabilities?, usage}`. `run_episode(spec, config, policy, pool) -> episode record`. Wrapper process cách ly để có deadline; timeout của mutating `step` không retry. Pin riêng scheduler/environment version và assert gamefile tại reset.

### Log append-only

- `run.json`: config đã resolve, commit, model revisions, env/game hashes, tokenizer, seed, schema/adapter/prompt/renderer versions, policy ID, K/R/E, split manifest hash.
- `steps.jsonl`: mỗi router decision: state/view hash, mask, choice, probabilities hoặc null kèm lý do, truncated fields, executor option outcome, `env_actions[]`, tokens/latency router/executor, status và yield reason.
- `env_actions.jsonl`: mỗi đề xuất lệnh và response, admissible hash/count, env step trước/sau, text observation (public), `done`, parse/invalid status. Score/won lưu **private** trong `episode.json`, không xuất hiện trong request model.
- `episodes.jsonl`: task ID, termination `stop|max_steps|env_done|budget_exhausted|timeout|router_error|environment_error`, official `won`, score, E/R dùng, total tokens tách router/executor, latency end-to-end và các thành phần, số invalid/noop, exposed-feedback policy, đánh giá khả dụng. Mọi termination vẫn chấm **trạng thái cuối** nếu simulator còn xác định được; lỗi setup/transition không được ghi là `won=false` thay vì NA.

## 7. Baseline và cách so sánh

| Cấu hình | Chính sách trên cùng loop |
|---|---|
| E3 router | Laya, Jev, LLM: chỉ khác hàm `select`; 4 role + STOP. |
| Random masked | Lấy mẫu đều từ choices available + STOP theo RNG seed cố định. |
| Rule | Luật state công khai: sau no-progress dùng `recovery`; khi thiếu vật chọn `explorer`; có vật/subgoal chọn `operator`; `planner` khi chưa có plan; STOP chỉ khi `done` hoặc hết budget. Chốt luật trên dev. |
| Fixed | Vòng `planner -> explorer -> operator -> recovery`, skip role unavailable theo mask; không dùng `won`. |
| E1 single | Một generalist cùng backbone có quyền lệnh env, chạy với E=50 và cùng deadline; prompt/call budget và cấu trúc context ghi rõ. Đây là đối chứng hệ thống, không phải kiểm định cô lập router. |

Với `done` public, runner dừng ngay; STOP sớm khi chưa `won` thì final `won=false`. Nếu router lỗi định dạng: `router_error`, không retry/fallback. E1 không cần router nhưng phải chịu cùng E, deadline và token/latency được báo riêng; số lần gọi mô hình có thể khác vì option có nhiều lệnh, nên thêm phân tích success theo chi phí ngang nhau. Cần chạy cùng game, đặt nhiệt độ 0, một rollout chính; các seed lặp chỉ đánh giá bất định model. Báo success seen/unseen và macro theo sáu task type; paired bootstrap/McNemar trên cùng game; token/cost/latency, số R/E, hit-cap, STOP sai, tần suất chuyển role, state sau recovery và phân phối xác suất. Không chọn game trên test theo outcome để chứng minh multi-agent có lợi.

## 8. Preflight và điều kiện đóng băng

1. Adapter giả: game đủ sáu loại, quan sát dài, lệnh invalid, no-op, success, `done` nhưng `won=false`, early yield, `K`/`R`/`E` chạm trần; schema validation và renderer 1024 token không cắt lõi.
2. Runtime probe ALFWorld thật trên 1–2 game train: đúng gamefile khi reset; 1 lệnh hợp lệ; `done` và `won` tách biệt; score và expert fields không lọt vào router/executor prompts; env được đóng. Probe này quyết định package lock.
3. Với cùng public state và role, các router phải nhận cùng bytes của view và agent input; log hash chứng minh. Check chuyển tác tử không reset game, không lặp mutating `step` sau timeout, không xem answer/expert plan.
4. Dev subset `valid_seen`: chốt K/R/E, prompt, role prereqs, cắt context; đo tỷ lệ hit-cap và floor effect. Nếu thay giao thức sau đó, tăng version và chạy lại tất cả router. Trước test, freeze manifest, configs, versions và checksums.
5. Main held-out seen và unseen: đủ các config trên cùng game IDs; audit thiếu episode và lỗi hạ tầng trước khi tính paired metrics. Không trộn `K=1` ablation với kết quả options `K=5`.

## Nguồn chính

- Puppeteer, *Multi-Agent Collaboration via Evolving Orchestration*, NeurIPS 2025, phụ lục A.4: https://proceedings.neurips.cc/paper_files/paper/2025/file/f1320d2e2842169c6fc89dcbd80e94d0-Paper-Conference.pdf
- ALFWorld paper/project: https://alfworld.github.io/ ; https://arxiv.org/abs/2010.03768
- ALFWorld API/config: https://github.com/alfworld/alfworld/blob/master/alfworld/agents/environment/alfred_tw_env.py ; https://github.com/alfworld/alfworld/blob/master/configs/base_config.yaml ; https://github.com/alfworld/alfworld/blob/master/README.md
