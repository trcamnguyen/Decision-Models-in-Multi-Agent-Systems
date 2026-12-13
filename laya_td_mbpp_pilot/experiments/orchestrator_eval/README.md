# Orchestrator evaluation on MBPP+ (pool_v1)

Measures how well each router picks **one** worker per MBPP+ task from the frozen pool
{W_A, W_D, W_E, W_F}. Spec: `documents/instruction/mbpp-orchestrator-eval-task.md` (v1.0).
A routing decision's outcome is a lookup in `../pool_selection/matrix.csv` (ε = 0); workers are not rerun
except for the 30-task check in Stage 5.

Run everything from this folder with the pilot environment: `..\..\.venv\Scripts\python.exe <script>`.

| File | Role |
|---|---|
| `data.py` | Read-only inputs: split, matrix, per-task worker tokens (raw logs), t1 cards, MBPP+ prompts |
| `baselines.py` | Stage 1: B0–B6 on dev/test, cross-check against `test_eval.json` |
| `router_input.py` | The single router input: state, `choice` question, options, option rotations, input hash |
| `measure_inputs.py` | Stage 2: Laya-token lengths of all 377 inputs, card-placement rule |
| `routers/` | Adapters, all returning one normalised `Decision` (`base.py`) |
| `modal_eval.py` | Modal GPU jobs: Qwen router (A6/A8), worker speed calibration |
| `calibrate.py` | Stage 2: prefill/decode speed of the 4 workers |
| `run.py` | Run routers on a split; writes `logs/<tag>/<router>.jsonl` |
| `cards.py` | Card variants: `t1` (frozen, with cost) and `t1-nocost` (main condition) |
| `modal_decision.py` | Modal GPU jobs: self-hosted Drex (A2) and PPLX decider (A3) |
| `choice_report.py`, `degeneracy_check.py`, `report_v2.py` | Stage 3: choice distributions, permutation checks, diagnostics D1/D3 |
| `metrics.py` | Accuracy, efficiency and paired statistics of one log tag |
| `verify_workers.py` | Stage 5: 30-task matrix check, worker latency check, single-request pass/fail flips |
| `determinism.py` | Stage 5: decisions that change when the same input is sent twice |
| `capability.py` | Stage 6: dev-only capability information (dev stats, k-means categories, nearest dev tasks) |
| `capability_rules.py` | Stage 6: rule routers R1–R3 using the same information, no model call |
| `capability_report.py` | Stage 6: confirmatory and exploratory statistics of C1–C3 |
| `CHANGELOG.md` | Every change to adapters, prompts or config made on dev |

Configs: `../../configs/orchestrators.yaml` (pinned routers, card placement), `../../configs/pricing.yaml`.
Outputs: `results/` (tables, summaries), `logs/` (decision logs, `spend_log.jsonl`), `fixtures/` (sample requests/responses).

API keys are read only from environment variables (`OPENROUTER_API_KEY`, `OPENAI_API_KEY`, `DREX_API_KEY`).
Test-split runs refuse to start unless the tag `orchestrator-eval-frozen` exists and the code matches it.
Stage 6 (capability cards, `run.py --session stage6`) needs the tag `capcards-frozen` instead.
