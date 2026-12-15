# Agent pool ALFWorld v3: bài học từ pilot ScienceWorld

> **Bản lưu lịch sử.** Lý do chia role vẫn hữu ích; backbone Qwen3-8B trong bản đề xuất này đã được thay bằng `qwen/qwen3.5-9b` cho pilot hiện tại. Xem [thiết kế ALFWorld v4](ALFWORLD_DESIGN_V4_CURRENT_VI.md).

**14/12/2026 — đề xuất pool SLM để chốt trên dev, chưa có kết quả ALFWorld.** Tài liệu này làm rõ và điều chỉnh mục pool/backbone của `ALFWORLD_HARNESS_DESIGN_V2_VI.md`; phần dataset, state, leakage, evaluator và log còn lại theo v2. Nếu nhóm freeze v3, tất cả router phải chạy lại trên cùng phiên bản; không ghép kết quả v2 và v3. Bản đề xuất 32B trước đây không đáp ứng ràng buộc SLM và được thay bằng cấu hình dưới đây.

## 1. Phạm vi chứng cứ ScienceWorld

Nguồn nội bộ: `runs/scienceworld/*/pilot30-*/metrics.json`, `public_trace.jsonl`, `private_eval.jsonl`, các `episodes/*/attempt-001/{final,decisions}.jsonl`, `configs/scienceworld/*` và `src/routerlab/scienceworld/{prompts,state,workflow}.py`. Các số dưới đây là thống kê lại các file này, **không** phải số liệu ALFWorld.

| Cohort / backbone worker | Policy | Thắng / 30 | Tổng executor calls | Router calls | Tín hiệu đáng chú ý |
|---|---|---:|---:|---:|---|
| Llama-3.3-70B-Instruct:deepinfra, generalist | single E1 | 3 | 609 | 0 | 17 `single_stop`; 13 `environment_done` |
| Cùng Llama, cùng 10 role | JEV E3 | 3 | 664 | 685 | 15 `router_budget_violation`, 6 `router_stop`, 9 `environment_done`; 185 `diagnose_recovery` |
| Cùng Llama, cùng 10 role | fixed E2 | 0 | 669 | 0 | 109 verifier feedback, 25 `fixed_stop` |
| Qwen3-8B + Qwen3.5-4B + Llama-3.2-3B hetero | JEV E3 | 2 | 753 | 777 | 20 `router_budget_violation`; 382 `diagnose_recovery` |
| Cùng hetero pool | LUNA E3 | 1 | 731 | 755 | `explorer_locator` 440 calls |

Chỉ ba hàng đầu có **worker backbone đồng nhất** và cùng 30 task để so trực tiếp; single E1 vẫn khác pool/role interface và JEV có chi phí router riêng. Hàng hetero khác cả model lẫn vai trò, không dùng để kết luận Qwen kém Llama hay JEV khác nhau do router. Pilot có một variation cho mỗi task type và một seed; không có bằng chứng thống kê rằng router không thể thắng single-agent nói chung.

Ba thắng của single là episode `ep-0015`, `ep-0016`, `ep-0019`; ba thắng của JEV Llama là `ep-0015`, `ep-0017`, `ep-0019`. Vì thế có **một thắng riêng mỗi phía**, không chỉ đơn giản là hai hệ giải cùng ba game. Điểm trung bình JEV Llama là 10.7 so với single -11.73 nhưng đó không phải cải thiện tỷ lệ thắng; điểm có thể âm và phụ thuộc termination.

### Dấu hiệu từ trajectory, giới hạn suy luận

1. `scienceworld/prompts.py` tạo 10 chuyên môn + STOP, nhưng role expertise là **preference**, mọi act-role vẫn có thể phát lệnh của role khác. `explorer_locator` thường được chọn mở đầu (25/30 với JEV Llama), sau đó nhiều self-loop: 134 lần `explorer_locator→explorer_locator`. Router có 11 choices và phải chọn **mỗi lệnh môi trường**, nên bị tính chi phí trên từng bước chuyển động đơn giản.
2. JEV hetero gọi `diagnose_recovery` 382 lần; trong 309 lần lệnh của role này giống ngay lệnh trước. Có 290/382 lần `public_changed=false` theo fingerprint của harness. JEV Llama gọi recovery 185 lần, trong đó 37 lần lặp lệnh trước và 41 lần `public_changed=false`. Fingerprint là proxy của text/look/inventory, **không phải chứng minh thế giới không đổi**; cặp số này chỉ ra mẫu bị kẹt đáng điều tra.
3. `ep-0016` là ví dụ single Llama thắng sau 15 lệnh, còn JEV Llama hết ngân sách sau chuỗi `go hallway`/`go greenhouse` qua Explorer, Recovery và Mechanics. Không thể nói role chuyên môn Mechanics làm tình huống này tốt hơn chỉ vì router đổi tên role; nhiều role tiếp tục phát cùng kiểu lệnh điều hướng.
4. Fixed Llama gọi `completion_verifier` 109 lần, nhưng verifier chỉ trả feedback, không gọi simulator. Vòng cố định `explorer→setup→domain→measurement→domain→verifier` làm mất lượt cần cho thao tác tự nhiên; `ep-0019` single và JEV cùng thắng trong 6–10 lệnh, fixed không thắng dù nhiều role luân phiên quan sát.
5. 15/30 JEV Llama và 20/30 JEV hetero chạm `router_budget_violation`: policy đã dùng hết 30 executor steps nhưng quyết định thêm role thay vì STOP ở quyết định cuối. Đây là vấn đề dừng/ngân sách; không được suy rằng cả 15/20 episode sẽ thắng nếu tự ép STOP. Trạng thái cuối vẫn được evaluator chấm.
6. Single cũng lặp: `ep-0017` phát `go outside` liên tục; JEV thắng task này. Do đó vấn đề không chỉ nằm ở router. Phép so ALFWorld phải đo cả chất lượng worker, handoff và độ khó/độ dài task.

## 2. Quyết định pool ALFWorld

**Bốn role + STOP** để hợp khuyến nghị n=4 của khung nhóm. Hai role tác động môi trường, một role tổ chức subgoal và một role kiểm chứng/chẩn đoán **chỉ bằng public evidence**. Cùng một backbone worker cho cả bốn để khác biệt role là prompt/quyền/handoff, không trộn thêm chênh lệch model. Router không cấp subtask tự do cho worker; worker nhận state công khai theo role card cố định.

| ID, role class | Input, quyền lệnh và output | Khi nào có giá trị; anti-pattern từ ScienceWorld |
|---|---|---|
| `explorer`, `act` | `goal`, public look/inventory/admissible list, ledger visited/unsearched, recent failures. Tối đa K proposal từng lệnh `go to`, `open`, `look`, `inventory`, `examine` nếu admissible. Trả `{found:[{exact_id, receptacle, observation_ref, env_step}],searched_locations,unknowns,yield_reason}`. | Dùng khi vị trí vật, dụng cụ hoặc đích chưa biết. Yield khi phát hiện đủ cho thao tác hoặc sau stall; không lang thang với cùng subgoal. |
| `operator`, `act` | Full admissible actions cần để `take`, clean/heat/cool, use/light, put/finish; **cũng có thể go/open/look** phụ trợ. Tối đa K proposals trong một option, mỗi proposal theo observation mới. Trả `{goal_milestone, executed_actions, evidence_refs, blocker, yield_reason}`. | Là role tạo phần lớn tiến triển; không bắt chuyển về explorer cho mỗi bước navigation. Tránh fixed cycle làm phân đoạn một chuỗi thao tác tự nhiên. |
| `subgoal_planner`, `analyze` | Không gọi env; đọc goal, object ledger và public feedback, ghi `{next_subgoal, prerequisites, missing_evidence, evidence_refs, based_on_state_version}`. | Có thể bỏ qua ở task ngắn. Chỉ hữu ích nếu kế hoạch làm thay đổi điều kiện hành động; không gọi mặc định đầu mỗi episode hoặc sau mỗi env step. |
| `grounding_diagnostician`, `verify` | Không gọi env; đọc current admissible list, public observations, last unsuccessful sequence. Trả `{failed_assumption, evidence_refs, corrected_prerequisite, proposed_different_test, based_on_state_version}` hoặc `no_new_diagnosis`; chỉ xác nhận tính nhất quán của public claims, không được đọc `won`. | Chỉ khả dụng sau một issue có thể chỉ ra bằng chứng. Không tự phát lại lệnh môi trường vừa thất bại. Không diễn giải bản thân là verifier của success. |

**Mask:** `explorer`/`operator` khi còn E và env chưa done; `subgoal_planner` khi còn router turn; `grounding_diagnostician` khi có issue/lệnh thất bại/lặp công khai (không chỉ vì đã qua một worker turn); STOP vẫn hiện khi có router decision. Chỉ mask theo điều kiện cơ học; router có thể chọn lại operator, quay lại explorer hoặc bỏ qua hai role suy luận. Giữ role card và thứ tự cố định; phát hiện `no_new_diagnosis` bằng việc không có evidence mới hoặc proposal mới; nó tiêu thụ lượt thật, không âm thầm thay thành lệnh do harness chọn.

`recovery` **không** phát env action. Đây là khác biệt quyết định với ScienceWorld, nơi recovery nhiều lần lặp chính lệnh cũ. Nếu cần thực hiện bước sửa, router phải chọn `operator`/`explorer` sau khi nhận diagnosis và worker phải tiếp tục dựa vào observation thực. `subgoal_planner` cũng không có quyền quyết định routing thay router.

Handoff là ledger có provenance `{object_exact_id, location, receptacle_open_state, observation_ref, env_step, stale_after_state_version}` và milestone theo `goal`, `observed/unknown` thay vì suy đoán thắng. Không tóm tắt bằng LLM trong state renderer; giữ raw observation cho worker, view router ≤1024 token theo giao thức chung. `done` chỉ kết thúc vòng; `won` private dành cho scorer.

## 3. Backbone cụ thể và đối chứng

**Bản v2 mới ghi “cùng backbone”, chưa chỉ định tên checkpoint.** Đề xuất cho freeze ALFWorld đầu tiên: **đồng nhất Qwen3-8B**. Model card công bố 8.2B tham số, Apache-2.0, hỗ trợ non-thinking. Đây là SLM theo ngưỡng vận hành dưới 10B mà đề tài dùng; ghi rõ ngưỡng trong báo cáo thay vì giả định mọi công trình định nghĩa SLM như nhau.

| Thành phần | Model đề xuất | Lý do và điều kiện |
|---|---|---|
| `explorer` | `Qwen/Qwen3-8B` | Khám phá là chặng dễ làm hỏng cả trajectory; không dùng model 4B mặc định chỉ vì role có tên explorer. |
| `operator` | **cùng `Qwen/Qwen3-8B`** | Cấp cùng năng lực cho chuỗi thao tác và hành động cuối. |
| `subgoal_planner` | **cùng `Qwen/Qwen3-8B`** | Tách role bằng output schema và lúc gọi, không bằng lợi thế model lớn hơn. |
| `grounding_diagnostician` | **cùng `Qwen/Qwen3-8B`** | Phép kiểm tra và đề xuất sửa đủ năng lực, tránh bottleneck do specialist yếu. |
| Single generalist | **cùng `Qwen/Qwen3-8B`** | So pool và single cùng năng lực cơ sở; tính đủ router/worker calls để đối chiếu chi phí. |

Đây là **checkpoint mục tiêu chưa được preflight endpoint ALFWorld** trong repo; pin revision, served ID, tokenizer, provider, response schema và retry policy sau smoke thật. Qwen3 mặc định bật thinking; bản chính dùng `enable_thinking=false` đã kiểm tra ở backend. Khung nhóm đề nghị `temperature=0` cho main, trong khi model card gợi ý sampling `temperature=0.7` ở non-thinking và cảnh báo greedy trong thinking mode. Vì vậy preflight phải xác nhận **effective** thinking/decoding và tỷ lệ lặp/parse trước khi freeze. Nếu T=0 gây lặp nghiêm trọng, chốt một protocol khác trên dev, chạy mọi policy với cùng decoding và báo seed; không đổi riêng một role hoặc một router giữa run.

**Thử nghiệm phụ tách biệt:** `Qwen/Qwen3-4B-Instruct-2507` (4.0B, non-thinking only) đồng nhất cho cả pool + single để đo ảnh hưởng quy mô SLM; hoặc chỉ thay `subgoal_planner` sang 4B trong một heterogeneity ablation có baseline phù hợp. Không gộp số liệu này với phép so chính 8B, và không so với Llama‑70B ScienceWorld như thể chỉ khác router. Model card của 4B-2507 không phải chứng cứ nó đã giải ALFWorld.

Router độc lập với worker: ví dụ Laya-TD, JEV, LLM router đều chỉ chọn một trong bốn role hoặc STOP trên cùng state; fixed/rule/random dùng đúng pool. Một baseline `two-role` explorer+operator và single generalist là ablation/hệ thống so sánh, không nằm cùng phép so router có cùng action space.

## 4. Budget và phép kiểm chứng bắt buộc

Giữ `E=50`, `K=5` **pilot** của bản v2, nhưng `R=16` vẫn chưa là luật chung xuyên dataset. Một lượt act chạy tối đa K lệnh từ phản hồi từng bước, yield khi tìm được object, xong milestone hoặc gặp stall; gọi router lại sau option, không sau mỗi `go to`. Thực nghiệm ALFWorld nên ghi số *model calls thực tế bên trong mỗi option* vì K=5 có thể vẫn là năm worker calls: giảm số lần router không đồng nghĩa giảm toàn bộ inference cost.

Kiểm tra theo thứ tự: (a) preflight Qwen3-8B/ALFWorld, `enable_thinking=false` hiệu lực và hidden-state sentinel; (b) dev train/seen subset để chọn K/R một lần và kiểm tra worker có thắng nổi task, prompt JSON và ledger không mất vật; (c) chạy **cùng game IDs** cho 4-role router, fixed, rule, single và 2-role ablation; (d) so success và success ở chi phí ngang nhau, env step, model calls, role turns, latency, lỗi dừng, role influence và tần suất lặp. Nếu cả single và pool đều có success sàn gần 0, trước tiên kiểm tra năng lực worker, môi trường và ngân sách; không chọn riêng task mà router thắng để kết luận tổng thể.

Điều kiện giữ hai role suy luận sau pilot: chúng tạo thêm thông tin hữu ích có evidence, làm operator chọn bước mới đúng hơn, tăng tỷ lệ thoát stall hoặc tỷ lệ thắng ở chi phí tương đương. Nếu chỉ đổi câu chữ mà không đổi hành vi, báo kết quả và thử pool hai role trong **run mới**. Không ép router qua planner/verifier để làm đẹp tỷ lệ sử dụng role.
