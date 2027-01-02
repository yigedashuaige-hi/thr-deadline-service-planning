# THR: Rescue Mission Planning for Ground–Air Robots

THR (Time-Dependent Hybrid Reachability) plans how a ground–air robot can reach a rescue site, land if it flies, and finish stationary ground service before a deadline while preserving battery reserve. Dynamic hazards make action feasibility depend on departure time. A departure-window compiler checks each action against an issued hazard forecast and makes the permitted departure times reusable by THR and an independent time-dependent A* search.

This repository supplies the **v1.0 scientific software and recorded evidence** for the current manuscript, **Planning Rescue Missions for Ground–Air Robots under Dynamic Hazards and Deadlines**. The accompanying manuscript is prepared for submission to Robotics and Autonomous Systems. The v1.0 tag and its historical ICAPS manuscript remain unchanged. A revision of the manuscript or this documentation is not a new scientific software release.

[Manuscript](paper/ras/Manuscript.pdf) · [Technical Supplement](paper/ras/Technical_Supplement.pdf) · [Quick Start](QUICKSTART.md) · [Reproduction guide](REPRODUCTION.md) · [Data index](DATA_INDEX.md) · [Implementation map](docs/IMPLEMENTATION_MAP.md) · [Citation](CITATION.cff) · [Archived evidence (DOI)](https://doi.org/10.5281/zenodo.25796825)

## Choose a starting point

| Goal | Entry |
|---|---|
| Check the recorded experiment matrices without running a planner | `python3 -m validation.validate_release` |
| Reconstruct the original E0/E1 statistics | [Quick Start](QUICKSTART.md#reconstruct-recorded-statistics) |
| Try one development mission | [Development demo](QUICKSTART.md#run-one-development-mission) |
| Inspect a recorded rescue execution or hazard forecast | [Raw-record extraction](REPRODUCTION.md#extract-recorded-executions-and-forecasts) |
| Repeat the full studies or fixed-input timings | [Fresh runs and budgets](REPRODUCTION.md#fresh-runs-and-budgets) |
| Find the code and configurations behind a method | [Method map](docs/IMPLEMENTATION_MAP.md), [source provenance](docs/EXPERIMENT_PROVENANCE.md) |

Download or clone the scientific artifact and run commands from its root. The existing [anonymous v1.0 snapshot](https://anonymous.4open.science/r/thr-deadline-service-planning-B900/) was checked on 2026-12-30 and currently lists availability through 2027-04-19. The public GitHub repository provides code, configurations, data indices and reproduction commands. Long-term archive details are recorded in [the archive guide](docs/RELEASE_AND_ARCHIVE.md).

## Evidence at a glance

| Study | Independent instances | Conditions per instance | Recorded missions |
|---|---:|---:|---:|
| E0 nominal | 192 | 9 | 1,728 |
| E0 stress | 288 | 9 | 2,592 |
| E1 main | 576 | 7 | 4,032 |
| E1 prediction | 96 | 3 methods × 2 prediction regimes | 576 |

The release contains **8,928 recorded missions**, plus a fixed-input study with 72 public inputs from 24 other instances, 864 timed calls, and 288 separately profiled calls. A controlled compilation study contains 240 paired query workloads on eight reused instances, with 41,568 matching predicate pairs (83,136 evaluator calls).

| Method | E0 nominal /192 | E0 stress /288 | E1 main /576 |
|---|---:|---:|---:|
| THR | 147 | 211 | 522 |
| Forward | 116 | 106 | 263 |
| BM-MCTS-style | 143 | 209 | 508 |
| Ground-only THR | 72 | 41 | 223 |
| TD-A*-Windows | — | — | 522 |
| TD-A*-Direct | — | — | 521 |

THR and TD-A*-Windows have equal E1 delivery totals but different successful instances. BM-MCTS-style adapts bimodal tree sampling to the shared rescue task. Complete method conditions, paired outcomes, uncertainty estimates, execution records and computational costs are indexed in [DATA_INDEX.md](DATA_INDEX.md).

Compilation benefits depend on the cost of constructing windows and how often they are reused. For one long Ground action under one issued forecast, the recorded median Direct/Windows speedup changes from 0.41× at one departure-time query to 3.22× at eight and 12.17× at thirty-two. These are occupancy-query workloads, separate from whole-mission outcomes. A forecast refresh halfway through eight queries reduces the corresponding speedup to 1.51×. The useful budget is same-action reuse within a decision cache lifetime; each new decision starts a fresh cache. Additional RAS topology checks and MCTS budget measurements are separate studies; they do not alter the original v1.0 data or these analysis units.

An independent 48-input MCTS budget study retains all five simulation counts (32/64/128/256/512), completing 45/42/45/42/44 missions respectively; THR completes 43 and TD-A*-Windows 45. All paired completion-difference intervals against THR span zero. At 32 simulations the pooled decision p90 is 662 ms, versus 176 ms for THR and 188 ms for TD-A*-Windows. Thus lower budgets narrow the original fixed-256 latency gap, without a monotonic completion gain. [Complete data, frozen protocol and reconstruction](data/ras-mcts-budget/README.md).

## Runtime and reproducibility

The planning core uses Python's standard library. The portable analysis environment is pinned in [environment/requirements-lock.txt](environment/requirements-lock.txt); the Docker runtime uses Python 3.10.12. The recorded studies used Ubuntu 22.04.5, Python 3.10.12 and NumPy 1.21.5 on an Intel i7-14650HX. The portable analysis lock uses NumPy 1.26.4. [REPRODUCTION.md](REPRODUCTION.md) explains these environment identities, computation timing, original budgets and fresh-run commands.

Reconstructing statistics reads the recorded outcomes and runs no planner. Fresh mission outcomes can change with hardware because control computation consumes mission time. There is no process memory cap in the original protocol; peak resident memory is recorded.

## Repository layout

| Path | Contents |
|---|---|
| `planners/` | THR, independent temporal A*, Forward, BM-MCTS-style and component controls |
| `hybrid_benchmark/`, `e1_public/` | Task contracts, generators, forecasts, FAST execution and charged control computation |
| `experiments/` | Study runners, statistics reconstruction, fixed-input timing and raw extraction |
| `configs/` | Original protocols, seeds, method settings and complete registries |
| `data/` | Recorded mission tables, summaries, fixed-input evidence and indexed raw records |
| `data/compilation_regimes/` | Controlled query streams, complete results and original analysis scripts |
| `analysis/`, `figures/` | Statistical routines, summary plotting and historical publication assets |
| `tests/` | Original search, interface, occupancy, statistics and runner checks |
| `paper/` | Preserved ICAPS manuscript, supplement and source; see [historical-paper guide](paper/README.md) |

[VERSION](VERSION), [MANIFEST.json](MANIFEST.json) and [experimental provenance](docs/EXPERIMENT_PROVENANCE.md) identify v1.0, its scientific source trees and the original code/configuration mappings. [docs/PAPER_MAP.md](docs/PAPER_MAP.md) is the historical ICAPS evidence map; its figure numbering is not the RAS figure numbering.

## Citation and reuse

[CITATION.cff](CITATION.cff) identifies the scientific software as v1.0 and separately records the current unpublished manuscript. The manuscript is identified as unpublished until a formal publication exists.

Original software uses the [MIT license](LICENSE); original generated experimental data use [CC BY 4.0](DATA_LICENSE.md). [Licensing scope and exclusions](docs/LICENSING.md) preserve third-party terms and distinguish publication artwork from code and data.
