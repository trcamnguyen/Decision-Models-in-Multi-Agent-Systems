# Changelog: orchestrator evaluation

Every change to prompts, adapters, config or card placement. Changes are only allowed on dev (Stage 2–3);
nothing changes after the freeze tag.

## 2026-12-13 — Capability cards C1–C3 (stage 6; frozen with tag `capcards-frozen` before any test episode)
New question, posed after the C0 test results were known: do the routers miss the baselines because the input lacks
capability information, or because they cannot use it? C0 (`t1-nocost`, stage 5) is not rerun and its inputs are unchanged
(`tests/test_capability_cards.py` checks every stage-5 `input_hash`).
- Three card variants built from DEV labels only: `t1-devstats`, `t1-devcat`, `t1-devknn` (`capability.py`,
  `configs/capability_cards.yaml`). This deliberately relaxes rule C6 (no run results in cards). Question, options, balanced
  order and card placement are the same as in the main condition.
- Choices the plan left open, fixed here: the workers in a "solved by" line follow the task's card order (a fixed order would
  put W_A first on every task); neighbours are listed most similar first; a rule-router tie is resolved by the R1 ranking among
  the tied workers; the Holm family is all 8 routers; the permutation p is one-sided ("beats").
- `cap_smoke` is three tags (`cap_smoke_devstats`, ...), because the same task under one tag would give duplicate episode ids.
  On dev tasks only `t1-devknn` leaves the task itself out; `t1-devstats`/`t1-devcat` (and R1/R2) include the task's own
  label on dev, so dev numbers for them are optimistic and are used only to check the plumbing.
- `run.py` stops if any input exceeds 1,024 Laya tokens. Maximum over the 277 test tasks (decision / generative rendering):
  devstats 369/395, devknn 524/550, devcat 397/423, so k stays 5.
- The stage-5 session now refuses to run, since the code differs from `orchestrator-eval-frozen`. This is intended.

## 2026-12-12 — Last changes before the freeze (no change to any router input or decision)
- `verify_workers.py` (Stage 5): reruns the original generation batches that contain the 30 test tasks and checks
  Plus pass against `matrix.csv`; sends the same tasks as single requests to validate the latency estimate and to
  count pass/fail flips per worker. All 4 workers run on all 30 tasks, a superset of the pairs the routers choose.
  Rehearsed on dev only, with batches cut down to dev tasks, so no test task was generated before the freeze.
- `determinism.py` (Stage 5): decisions that change when the same input is sent twice. On dev (20 inputs shared by
  `v2_dev` and `v2_d1_nocost`): A4 changed 1/20 decisions (max probability difference 0.09); every other router 0/20.
  This corrects the Stage 2 note below: Jev's choice, not only its probabilities, can vary between calls.
- A7 log flag `provider_mismatch` compared "Cerebras" (API) with "cerebras/fp16" (config) and was therefore always
  true in the Stage 3 logs; it now compares the provider name only. Logged flags are unchanged and should be ignored.
  The API response does not confirm the fp16 variant; that rests on the pinned request (`allow_fallbacks` false).
- Checked: no option mask and no STOP in v2. All 4 workers are offered on every decision (800/800 dev records).

## 2026-12-11 — Main condition v2 after Stage 3 (approved; one round only, rules fixed before running)
Trigger: in the initial design 6/8 routers chose W_A on ≥ 99% of dev tasks (`results/dev/choice_report.json`,
`degeneracy_check.json`). The initial-design logs (`logs/smoke`, `logs/dev`, `logs/perm`) are kept unchanged and
will be reported as a sensitivity finding.
1. **Interface fix (all routers):** option description = worker id for every router (as the A3 adapter already did),
   so all routers get the same option descriptions.
2. **Design change for the main condition (objective a):** cards without any cost signal (`t1-nocost`, `cards.py`):
   no "Relative cost per token" line and no "uses fewer/more output tokens" clause; size, specialization, family and
   plan/direct strategy kept. Reason, independent of accuracy: objective (a) does not consider cost. The `t1` card with
   cost is kept for objective (b). `check_cards.py` P1–P4 on the new cards: pass (word-length max/min 1.15;
   `results/check_cards_nocost.txt`).
3. **Option order (main condition):** balanced rotation per task: dev/test tasks shuffled with seed 2026 and assigned
   rotation k = i mod 4, fixed per task id, so each worker is shown first on 1/4 of the tasks (dev 25/25/25/25,
   test 70/69/69/69). The Workers block in the state follows the same order. Reason: the fixed order tied W_A to
   position 1, a systematic bias.
- Diagnostics (reported only, never used to choose), 20 dev tasks × 4 rotations, all 8 routers:
  D1 = cards with vs without cost signal (both after fix 1); D3 = Workers block fixed in canonical order, only the
  option list rotates (rotation 0 shared with D1 no-cost).
- Then all 100 dev tasks for the 8 routers under v2. If a router still collapses, that is recorded as a result.
- Router input length in the common tokenizer is now computed per input (`router_input.laya_lengths`).

## 2026-12-11 — A2/A3 self-hosting (before any A2/A3 decision was logged)
- A2 runs the Drex repo's `inference.py` (`load`, `decide`) on Modal L4 with the same System One payload as the
  hosted adapter. Drex renders an option with an empty description as its bare name, like Laya.
- A3 runs `autojev.model.DecisionModel.predict` (batch size 1, saved calibration temperature) on Modal A100-80GB.
- **Interface fix, A3 only:** PPLX's prompt shows options as letter codes + descriptions and never shows the option
  names. With the cards in the state every description is empty, so PPLX would see `A: `, `B: `, … with no link to
  the workers. The A3 adapter passes the worker id as the description when it is empty (`A: W_A`), which is the
  information Laya and Drex render for an empty description. Cards and question unchanged.
- A3 sessions (approved): Stage 3 = smoke + 100 dev + permutations in one container; Stage 5 = 277 test +
  30-task determinism rerun in one container (`run.py --session stage3|stage5`).
- size_b: Drex 8.95 (model card), PPLX 27 (fixed by the spec; actual 26.09B).

## 2026-12-11 — Deviations from the spec approved after Stage 2
- **A2 access:** the hosted Drex API retired `drex-v1.5` on 2026-11-08 and silently serves `drex-max-v1.2`
  for that name (`GET /v1/models`). A2 is self-hosted instead: `nace-ai/drex-v1.5@652a34c1ba24f0f6882e0ecb291e05d92b8897f1`
  on Modal L4 with the repo's own serving code.
- **A3 access:** OpenRouter lists `perplexity/pplx-decider-v1.1-27b` with no endpoint (no provider serves it).
  A3 is self-hosted instead: `perplexity-ai/pplx-decider-v1.1-27b@61eca6f0005b60e4b5f673c51fa2fd0035071314` on Modal
  A100-80GB with the repo's own inference code; calls are grouped so the model is loaded as few times as possible.
- **Cost measure (c) redefined** as "running cost under the actual deployment": API models use the API price;
  self-hosted models (Drex, PPLX, Qwen2.5-7B for A6/A8, and all 4 workers including W_F) use GPU-seconds of a
  single request × Modal unit price; Laya uses CPU-seconds × Modal CPU unit price. Assumption: an upper bound
  relative to batched serving.
- **Stage 5 verification changed:** the 30/30 matrix check reruns exactly the original batches that contain
  the 30 tasks (vLLM is not batch-invariant: in Stage 2 calibration, single-request outputs differed in length
  from the batched originals on 3–6/20 tasks for W_D/W_E/W_F). Latency is measured with single requests; those
  single-request outputs are also scored, and the number of tasks whose pass/fail flips is reported per worker
  (ε under deployment).
- **Threats to validity (for the report):** hosted Drex swaps the model behind a version name without notice;
  Jev's probabilities are not deterministic (same choice, probabilities vary across repeats in the smoke test).

## 2026-12-11 — Stage 2 (initial version)
- Worker per-task tokens come from `pool_selection/main/raw/W_*.jsonl`, because `cost_log.json` only has
  aggregate GPU time. Checked against the M8 column of `matrix.csv` on all tasks. (Approved by the user.)
- Laya option budget for the card-placement rule: `head_max_len` 256, `max_len` 1024. (Approved by the user.)
- Card placement = **state**. The SDK caps every rendered option at 48 tokens, and the W_A/W_D/W_E cards
  render to 51/51/49 Laya tokens, so `criteria` would cut 3 cards on all 377 tasks
  (`results/input_measure.json`).
- State = the MBPP+ `prompt` field verbatim (as inserted into the worker prompt), followed by a
  `Workers:` block with the 4 t1 cards in option order. Question: "Which worker is most likely to solve
  this task correctly?" Options W_A, W_D, W_E, W_F with an empty description.
- A6/A8 prompt = state + question + option list + one line asking for only the worker ID (no system prompt,
  Qwen chat template default). A6 = exact sequence log-prob of each ID continuation, normalised over the 4.
  A8 parser: valid only if the output names exactly one distinct option ID.
- vLLM for A6/A8 and worker calibration: pool-selection engine settings, except prefix caching turned off
  (prompt log-probs for cached tokens; isolated per-request latency).
