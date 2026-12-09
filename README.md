# THR: Deadline–Service Ground–Air Rescue Planning

**Time-Dependent Hybrid Reachability (THR)** plans deadline-feasible rescue sequences: a legal sequence of Ground/Air motion and transitions, sufficient battery reserve, and stationary delivery service before a mission deadline. Departure-window compilation turns swept forecast-occupancy checks into reusable temporal queries for both THR and an independently implemented time-dependent A* planner.

This repository accompanies **Departure-Window Compilation for Deadline–Service Ground–Air Rescue**. Release **v1.0** contains the planner implementations, the computation-charged FAST simulator, E0/E1 generators and seeds, recorded outcomes and public observations, and the statistical and visualization tools used to study delivery, modal restoration and computation.

[Paper](paper/ICAPS_Paper.pdf) · [Technical supplement](paper/Technical_Supplement.pdf) · [Evidence map](docs/PAPER_MAP.md)

<p align="center"><img src="figures/assets/Figure2_THR_Architecture.png" width="760" alt="THR planning and feedback architecture"></p>

## Quick start

Python 3.10.12 runs the FAST planning core with the standard library. For analysis and plotting, install the pinned dependencies in a separate environment:

```bash
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r environment/requirements-lock.txt
python3 -m experiments.run_missions --demo \
  --output results/reproductions/demo
```

The demo runs one fixed E1 development scene with THR, printing the delivery outcome, terminal reason, decision count and planning time. Its output directory contains the manifest, public planner observations, complete event stream, fees and execution feedback. The terminal outcome is measured from execution; a forecast witness and completed delivery are distinct results.

Docker provides the same commands in an isolated runtime:

```bash
docker build -f environment/Dockerfile -t thr-paper1:reproduction .
bash environment/run.sh -m experiments.run_missions --demo \
  --output results/reproductions/docker-demo
```

The release image uses Python 3.10.12 with pinned analysis packages. The recorded studies used Ubuntu 22.04.5 / Python 3.10.12 / NumPy 1.21.5 on an Intel i7-14650HX. `environment/original_dev_container.sh` preserves that original local-image launcher; an already imported original image can also be selected with `THR_IMAGE=ubuntu2204:backup bash environment/run.sh ...`. Control-side computation is charged to mission time, so fresh execution timings and closed-loop outcomes depend on the machine. Recomputing recorded statistics gives the paper's original evidence directly.

## Recompute the paper results

```bash
python3 -m experiments.reproduce_statistics --output outputs/statistics
python3 analysis/e0_ground_bound_counts.py
python3 figures/plot_paper.py --output outputs/figures
```

The first command reconstructs all original E0/E1 marginal estimates and paired comparisons, including their prespecified multiplicity correction, and checks them against the recorded analysis. It also reproduces the existing descriptive p90 bootstrap using the 24 base clusters. It runs no planner. The Ground-bound command reports the recorded nominal/stress mechanism counts. The plot command produces vector PDF/SVG and PNG summary plots directly from released tables. Original publication artwork is in `figures/assets/`; figure sources and table mappings are listed in [docs/PAPER_MAP.md](docs/PAPER_MAP.md).

| Study | Independent bases | Methods / conditions | Recorded tasks |
|---|---:|---:|---:|
| E0 nominal | 192 | 9 | 1,728 |
| E0 stress | 288 | 9 | 2,592 |
| E1 main | 576 | 7 | 4,032 |
| E1 prediction | 96 | 3 × 2 prediction regimes | 576 |

E0 and E1 main comprise **8,352 missions**; the separate prediction study brings the release to **8,928 missions**. The window mechanism study contains **72 fixed public inputs from 24 additional bases**, **864 timed calls**, and **288 separately profiled calls**. Calls and timing repeats retain their original analysis units.

A further controlled compilation study reuses eight public instances in **240 paired query workloads**. Its retained streams contain **41,568 matching predicate pairs (83,136 calls across both evaluators)** and vary repeated queries, action diversity, forecast refresh and numerical fallback. For the same long Ground action under one forecast, median Direct/Windows speedup is 0.41× at one departure-time query, 3.22× at eight distinct times and 12.17× at thirty-two. These are evaluator workloads, separate from the E0/E1 closed-loop missions. Implementation-based construction, storage and query costs are detailed in Supplement Section 3.7. The full streams, 30-cell matrix, cost-stage measurements, figures and reconstruction scripts are in [`data/compilation_regimes/`](data/compilation_regimes/); its `SHA256SUMS` verifies the curated evidence package.

### Recorded delivery counts

| Method | E0 nominal /192 | E0 stress /288 | E1 main /576 |
|---|---:|---:|---:|
| THR | 147 | 211 | 522 |
| Forward | 116 | 106 | 263 |
| BM-MCTS-style | 143 | 209 | 508 |
| Ground-only THR | 72 | 41 | 223 |
| TD-A*-Windows | — | — | 522 |
| TD-A*-Direct | — | — | 521 |

All methods, component interventions and terminal categories are retained in the complete tables. The BM-MCTS-style implementation adapts bimodal tree sampling to the shared rescue task; its source and resource settings are supplied alongside the other methods.

## Execute the studies

Each invocation creates a new output directory, and each mission runs in a fresh process with the original method order and budgets. CPU execution is serial; no GPU is needed. Start with the development demo before scheduling the complete studies.

```bash
# E0: 480 bases × 9 conditions, including component comparisons.
python3 -m experiments.reproduce_e0 --output results/reproductions/e0

# E1 main: 576 bases × 7 methods.
python3 -m experiments.reproduce_e1 --output results/reproductions/e1

# E1 prediction: 96 bases × 3 methods × 2 issued-prediction regimes.
python3 -m experiments.run_missions --study e1 --suite degradation \
  --output results/reproductions/prediction

# Fixed public-input timing: 72 inputs × 4 configurations × 3 repetitions.
python3 -m experiments.reproduce_timing --output outputs/timing
```

For targeted execution, use `--base`, `--method` or `--limit` with the mission runner; the complete design is saved before execution. Recorded files stay in `data/`; new missions are written under `results/reproductions/`. Deterministic searches use an expansion cap of 3,000, BM-MCTS-style retains 256 simulations and depth 64, and all methods retain the 5 s decision guard and 64-macro episode ceiling. Full serial studies should be scheduled as CPU batch jobs; the released resource tables provide per-episode computation and memory measurements. The original 4,608 E1 missions consumed 3.43 aggregate fresh-process hours on the recorded host.

## Inspect original execution and public forecasts

`data/raw/` contains a 32-part, approximately 1.5GiB lossless compressed stream covering every recorded mission and the fixed-input study. Install the standard `zstd` command to extract records. A base selector or raw-path prefix keeps the extracted selection small. The base-to-cell mapping is in `data/raw/INDEX.csv`:

```bash
# The E1/main/0432 forecast-window and LAND-rejection case used in Figure8.
python3 -m experiments.unpack_raw --e1-base 432 \
  --output outputs/case-0432

# Complete release: events, manifests, summaries, public inputs and resource records.
python3 -m experiments.unpack_raw --output outputs/raw-records
```

Extraction streams the archive and recompresses event/public-input payloads as gzip, avoiding a 69GB uncompressed intermediate. The scientific payloads preserve the original decompressed bytes. Experiment-scheduler authorization tokens are excluded. Public-input pickles retain their original Python classes, so load trusted release pickles with this repository on `PYTHONPATH`. Realized-hazard records are execution evidence; planners receive only the issued public observation/forecast interface.

## Repository layout

| Directory | Contents |
|---|---|
| `planners/` | THR, Forward, BM-MCTS-style, independent temporal A*, and component controls |
| `hybrid_benchmark/` | Shared contracts, E0 generator, public observation model, FAST backend, metrics and charged execution |
| `e1_public/` | E1 correlated hazards, issued forecasts, Direct/Windows evaluators and analysis |
| `experiments/` | Portable demo, full-study, fixed-input timing, raw extraction and statistics entry points |
| `configs/` | Original protocols, complete registries, seeds and method configurations |
| `data/` | Recorded episode tables, summaries, paired analyses, timing inputs and full raw records |
| `data/compilation_regimes/` | Controlled query streams, existing-call reuse measurements, cost-model analysis and source figures |
| `analysis/` | E0 statistical routines and the existing-data tail analysis |
| `figures/` | Data-driven plot command and publication SVG/PDF/PNG assets |
| `tests/` | Original nonphysical correctness and runner tests |
| `paper/` | Anonymous manuscript, technical supplement and LaTeX source |
| `results/paper1-thr-v3-adoption-v1/` | Analysis helpers at the paths required by regression tests |

All methods are distributed in **v1.0**, identified by the Git tag and [`VERSION`](VERSION). [`MANIFEST.json`](MANIFEST.json) records the scientific source/configuration trees and module checksums. The [implementation map](docs/IMPLEMENTATION_MAP.md) gives method entry points; [experimental provenance](docs/EXPERIMENT_PROVENANCE.md) preserves the source identities, configuration mappings and earlier code hashes used by the recorded experiments. Code and evidence paths remain compatible with those records.

## Correctness checks

```bash
bash environment/check.sh
```

Allow at least 2 GB free space in the test filesystem for the original runner-storage checks. This runs the 62 original tests included with the E0/E1 snapshots: finite-model search and component properties, public-input separation, occupancy/window agreement, statistical fixtures, charged dispatch, interruption persistence and output protection. The release validation also exercises the fixed development demo, original-statistics reconstruction and data-driven plotting.
