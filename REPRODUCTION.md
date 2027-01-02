# Reproduction guide

[Quick Start](QUICKSTART.md) covers matrix checks, recorded statistics, summary plots and one development demo. [DATA_INDEX.md](DATA_INDEX.md) locates the complete evidence. All commands below run from the artifact root.

## Environments

| Use | Environment |
|---|---|
| Recorded E0/E1 runs | Ubuntu 22.04.5; Python 3.10.12; NumPy 1.21.5; Intel i7-14650HX; approximately 15 GiB host RAM |
| Portable analysis and Docker runtime | Python 3.10.12; dependencies pinned in `environment/requirements-lock.txt`, including NumPy 1.26.4 |
| Original local-image launcher | `environment/original_dev_container.sh`; requires the author's already imported original image |

The planning core uses the Python standard library. Statistics and plotting require the pinned NumPy/SciPy/Matplotlib environment. No GPU is needed. The Docker build uses `environment/Dockerfile`; the runtime wrapper is `environment/run.sh`. If the original local image is available, select it with `THR_IMAGE=ubuntu2204:backup bash environment/run.sh ...`; this image is not downloaded or distributed by the repository.

Control computation includes preparation, forecast access, complete planning and dispatch, charged to mission time as stationary holds. Simulation-engine integration and record serialization are outside these control-computation intervals. Because this is a computation-charged simulation, newly timed runs can have different mission outcomes on another host. Recorded-statistics reconstruction reproduces the published evidence directly.

## Fresh runs and budgets

These commands launch new simulations. They are provided for replication; they are not needed to inspect the original results.

```bash
# E0 nominal and stress: 480 instances × 9 conditions.
python3 -m experiments.reproduce_e0 --output results/reproductions/e0

# E1 main: 576 instances × 7 methods.
python3 -m experiments.reproduce_e1 --output results/reproductions/e1

# E1 prediction quality: 96 instances × 3 methods × 2 regimes.
python3 -m experiments.run_missions --study e1 --suite degradation \
  --output results/reproductions/prediction

# Fixed public inputs: 72 inputs × 4 configurations × 3 timing repeats.
python3 -m experiments.reproduce_timing --output outputs/timing
```

Each mission runs in a fresh process, serially, with the original method order and budgets. The mission runners write only to a newly created directory under `results/reproductions/`; the timing runner also requires a new output directory. Use `--help` for selectors. For example, a targeted E1 mission can be selected with `--study e1 --suite main --base 0 --method THR-Full`; add a new `--output results/reproductions/...` directory before execution. The fixed-input timing command accepts `--input`, `--method` and `--limit`.

| Level | Original setting |
|---|---|
| Each planning decision | 5 s wall-time guard |
| Deterministic search | 3,000 effective expansions |
| BM-MCTS-style | 256 simulations, depth 64 |
| Mission | Deadline from the instance; at most 64 macro-actions |
| Process memory | No separately imposed memory cap; whole-process peak RSS recorded |

There was no additional whole-mission wall-time budget. The 64-macro episode limit and mission deadline are distinct from the decision guard. The original E1 main and prediction runs (4,608 missions) used 3.43 aggregate fresh-process hours on the recorded host. Raw resource tables include unsuccessful episodes. Exact nondefault settings and seeds are in [configs/e0/freeze.json](configs/e0/freeze.json), [configs/e1/freeze.json](configs/e1/freeze.json) and the [implementation map](docs/IMPLEMENTATION_MAP.md).

## Extract recorded executions and forecasts

Full original events and public inputs are stored in 32 concatenated `data/raw/records.tar.zst.part-*` files. [data/raw/CONTENTS.json](data/raw/CONTENTS.json) gives 1,572,797,851 compressed bytes and 69,224,949,906 logical bytes. All parts must be present, even when extracting one case, because the archive is streamed sequentially. A path filter limits extracted storage, not the amount of compressed input scanned.

Install the standard `zstd` executable. [data/raw/INDEX.csv](data/raw/INDEX.csv) maps each study, instance, method and prediction regime to its exact archive prefix.

```bash
# Recorded E1 main instance 432: forecast-window and LAND-rejection case.
python3 -m experiments.unpack_raw --e1-base 432 \
  --output outputs/case-0432

# Recorded successful THR / unsuccessful Forward E0 comparison.
python3 -m experiments.unpack_raw \
  --prefix e0/nominal/dynamic_multi_route/0000/ \
  --output outputs/e0-service-case

# Entire recorded archive; allow sufficient disk space.
python3 -m experiments.unpack_raw --output outputs/raw-records
```

Extraction writes JSON directly and recompresses large event/public-input payloads as gzip, avoiding a fully uncompressed 69 GB intermediate. The decompressed scientific payloads keep their original bytes. Public-input pickles require the repository's Python classes on `PYTHONPATH`; load only trusted artifact pickles. The execution backend owns realized hazards; planners receive the issued public observation/forecast interface.

## Compiler mechanism evidence

The fixed-input tables are in `data/timing/`. Direct and Windows are compared within each searcher on the same input; calls at three observation times are nested within 24 independent instances. Three timing repeats are not additional instances.

The controlled-query study is in [data/compilation_regimes/](data/compilation_regimes/README.md). Its full streams, protocol, summaries, stage costs and source bindings are preserved. The historical reconstruction scripts refer to the original project layout and some rebuild outputs in place; they are not drop-in commands for this artifact root. Follow that study's guide in a separate working copy with its listed original inputs. Do not run `streams.py freeze` or `streams.py run` over the completed study. The source tables, retained answers and hashes can be inspected without launching a measurement.

The independent RAS topology checks have a separate protocol and all-result attachment. They are not part of the original v1.0 matrix and are not pooled with E0/E1. The current artifact does not silently substitute their inputs or outcomes for historical records.

## Original correctness checks

```bash
bash environment/check.sh
```

This runs the 62 original checks supplied with the E0/E1 snapshots, covering finite-model search, interface separation, occupancy/window agreement, statistics and runner behavior. Allow at least 2 GB of free test storage for the original storage checks. The test command is separate from complete scientific experiment replication.

## Scientific identity

The scientific release is **v1.0**, Git commit `fe2d5d2a6d3f9b39b54570c69fe1b0cd2eee434c`. [MANIFEST.json](MANIFEST.json) records source-tree identities and key module/protocol SHA-256 values. [docs/EXPERIMENT_PROVENANCE.md](docs/EXPERIMENT_PROVENANCE.md) maps earlier experimental implementation identifiers to their actual files. Documentation and manuscript updates do not retag v1.0 or rewrite recorded data.

## Independent MCTS budget evidence

Download and extract [RAS_MCTS_Budget_Data.zip](data/ras-mcts-budget/RAS_MCTS_Budget_Data.zip), then follow `RAS_MCTS_Budget_Data/results/ras-mcts-budget-20270102/README.md`. Read-only analysis runs no planner. The complete archive includes the unchanged frozen planning/runtime sources, all 336 formal episodes, the excluded launch check, both latency definitions, paired uncertainty and all joint-success resource summaries. The protocol and fresh-run instructions keep this exploratory subset separate from original E0/E1.

## Long-term evidence archive

[Zenodo DOI](https://doi.org/10.5281/zenodo.25796825) supplies the complete original v1.0 code/indexed evidence, topology attachment and all 32 raw fragments. See [archive contents and integrity checks](docs/RELEASE_AND_ARCHIVE.md).
