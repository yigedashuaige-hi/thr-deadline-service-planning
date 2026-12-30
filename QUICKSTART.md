# Quick Start

Run these commands from the artifact root. Begin with the recorded evidence; a complete new experiment is optional.

## Check the recorded matrix

```bash
python3 -m validation.validate_release
```

This standard-library check verifies the original registry/seed/order mapping, all 8,928 recorded summaries, and complete E0/E1/fixed-input matrices. It runs no planner and downloads no data.

## Reconstruct recorded statistics

Use the recorded Python 3.10.12 runtime, or the pinned Docker image below. For a local analysis environment:

```bash
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r environment/requirements-lock.txt
python3 -m experiments.reproduce_statistics --output outputs/statistics
python3 analysis/e0_ground_bound_counts.py
```

Use a new output directory. The statistics command checks the reconstructed estimates and paired comparisons against the original analyses, including the existing clustered p90 bootstrap. It writes `outputs/statistics/validation.json` and reconstructed analyses; it performs **zero fresh performance runs**. The portable dependency lock and original recorded runtime are distinguished in [REPRODUCTION.md](REPRODUCTION.md#environments).

To generate numeric summary plots from the released tables:

```bash
python3 figures/plot_paper.py --output outputs/figures
```

These are data-driven summary views, not a rebuild of every historical publication layout. See [DATA_INDEX.md](DATA_INDEX.md) for the source tables and manuscript-specific figure maps.

## Run one development mission

```bash
python3 -m experiments.run_missions --demo \
  --output results/reproductions/demo
```

The demo runs one fixed E1 development scene with THR. It reports the measured execution outcome, terminal reason, number of planning decisions and planning time. It writes the selected design, manifests, events and feedback to a new directory under `results/reproductions/`. Use a different directory for each run; the runner protects existing outputs. A predicted feasible mission and a completed delivery are separate recorded outcomes.

## Use Docker

```bash
docker build -f environment/Dockerfile -t thr-paper1:reproduction .
bash environment/run.sh -m validation.validate_release
bash environment/run.sh -m experiments.reproduce_statistics \
  --output outputs/docker-statistics
bash environment/run.sh -m experiments.run_missions --demo \
  --output results/reproductions/docker-demo
```

Building the image needs network access. The run wrapper disables network access during execution and mounts this artifact at `/workspace`. It writes new outputs to the mounted output directories.

For raw-record extraction, full-study commands, resource budgets and case lookup, continue with [REPRODUCTION.md](REPRODUCTION.md). The 32 raw archive parts are needed only for extracting full original events/forecasts, not for matrix checks or statistics reconstruction.
