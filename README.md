# Dynamic Router Lab

## τ²-Bench · Jev-LiteMAS

[Kiến trúc chung cho decision model](routerlab/docs/TAU2_DECISION_MODELS_VI.md) · [Các thí nghiệm](routerlab/docs/TAU2_EXPERIMENTS_VI.md) · [Cài đặt](routerlab/docs/TAU2_REPRODUCTION_VI.md)

Nhánh `codex/tau2-bench` dùng Jev-LiteMAS với feedback `prerequisite` cho các so sánh decision model. JEV là cấu hình tham chiếu. Global Single Dual được giữ cố định. [V4](routerlab/docs/TAU2_V4_RESULTS_VI.md) tạm dừng ở Pilot54.

[Global200](routerlab/docs/TAU2_GLOBAL200_RESULTS_VI.md) ghi nhận 156/200 task đạt với Jev-LiteMAS và 142/200 với Single. Có 36 cặp chỉ MAS đạt và 22 cặp chỉ Single đạt. Khoảng tin cậy 95% cho chênh lệch bao gồm 0. Không thể tách riêng đóng góp của định tuyến lại từng bước từ phép so sánh này.

Kiểm tra số liệu đã công bố bằng Python 3.10 trở lên, không cần API.

```powershell
python -B routerlab/scripts/verify_tau2_published.py
python -B routerlab/scripts/verify_tau2_report.py
```

[Báo cáo Pilot54 ban đầu](routerlab/docs/TAU2_DEVELOPMENT_REPORT_VI.md) · [Bảng kết quả lịch sử](routerlab/reports/tau2/README.md) · [200 cặp theo task](routerlab/docs/TAU2_GLOBAL200_MATCHED.csv)

## MBPP+ and other RouterLab experiments

This repository contains an independent experimental framework for evaluating dynamic
executor routing in multi-agent code-generation systems.

The current benchmark is MBPP+ through EvalPlus. The router observes public task state,
current code, sanitized Base Test feedback, action history, and remaining budget. It can
select one executor or `STOP`:

```text
coder | logic_reviewer | edge_case_analyst | repair_agent | STOP
```

Base Tests are executed automatically by the controller whenever code changes. Plus
Tests are private and run only for the initial and final code artifacts.

## Project

The complete implementation, configurations, tests, and documentation are in
[`routerlab/`](routerlab/README.md).

```text
routerlab/
  configs/                 E1, E2, E3 heuristic, and E3 model configurations
  docs/                    implementation plan
  src/routerlab/           experiment runtime
  tests/                   unit tests for contracts, isolation, routing, and metrics
```

## Installation

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e .\routerlab
```

## Quick verification

```powershell
$env:PYTHONPATH="$PWD\routerlab\src"
python -m unittest discover -s routerlab\tests -v
```

## Pilot

```powershell
cd routerlab
routerlab manifest --config configs\mbpp_e1.yaml --limit 50 --output manifests\mbpp_plus_pilot50_s42.json
routerlab run --config configs\mbpp_e3_heuristic.yaml --manifest manifests\mbpp_plus_pilot50_s42.json --run-id pilot50-s42
```

See [`routerlab/README.md`](routerlab/README.md) for the full protocol and commands for
all experiment configurations.
