# Data and evidence index

[Quick Start](QUICKSTART.md) reconstructs the recorded statistics without rerunning planners. [REPRODUCTION.md](REPRODUCTION.md) covers runtime, fresh-run commands and raw extraction.

## Complete studies

| Evidence | Files | Analysis unit |
|---|---|---|
| E0 nominal and stress outcomes | [cells.csv](data/e0/cells.csv), [analysis.json](data/e0/analysis.json), [all_conditions.csv](data/paper/all_conditions.csv) | 192 nominal and 288 stress instances, each under 9 conditions |
| E1 main and prediction episodes | [episodes.csv](data/e1/episodes.csv), [methods.csv](data/e1/methods.csv), [contrasts.csv](data/e1/contrasts.csv), [statistics.json](data/e1/statistics.json) | Main: 576 instances × 7 conditions; prediction: 96 instances × 3 methods × 2 regimes |
| Task endpoints and deadline groups | [terminations.csv](data/e1/terminations.csv), [subgroups.csv](data/e1/subgroups.csv), [E0 endpoints](data/e0/all-endpoints.csv) | Recorded task outcomes, distinct from individual planning-call statuses |
| Complete recorded summaries | [recorded_summaries.jsonl.gz](data/recorded_summaries.jsonl.gz) | 8,928 original episode summaries and resource records |
| Call-level control work | [E0 decisions](data/e0/decisions.csv), [E0 fees](data/e0/fees.csv), [E1 calls](data/e1/calls.csv), [E1 fees](data/e1/fees.csv) | Calls and computation stages nested within episodes, including unsuccessful missions |
| Fixed-input timings | [timings.csv](data/timing/timings.csv), [aggregate.csv](data/timing/aggregate.csv), [paired.csv](data/timing/paired.csv), [profile-costs.csv](data/timing/profile-costs.csv) | 72 inputs from 24 independent instances; 864 timed and 288 separately profiled calls |
| Clustered timing summaries | [clustered-speedup.csv](data/timing/clustered-speedup.csv), [tail bootstrap](analysis/tail/tail_cluster_bootstrap.csv) | Resampling over the 24 instance clusters |
| Controlled departure-time queries | [study guide](data/compilation_regimes/README.md), [protocol](data/compilation_regimes/PROTOCOL.md), [full results](data/compilation_regimes/RESULTS.md), [paired workloads](data/compilation_regimes/new/paired_streams.csv) | 240 workloads on 8 reused instances; 41,568 predicate pairs, 83,136 evaluator calls |
| All raw executions and public forecasts | [INDEX.csv](data/raw/INDEX.csv), [CONTENTS.json](data/raw/CONTENTS.json), 32 `records.tar.zst.part-*` files | Exact `study`, `base`, `method`, `regime`, `raw_prefix` lookup |
| Code/configuration correspondence | [MANIFEST.json](MANIFEST.json), [implementation map](docs/IMPLEMENTATION_MAP.md), [experimental provenance](docs/EXPERIMENT_PROVENANCE.md) | v1.0 source trees, module checksums, registry and implementation identities |

The E1 episode table contains both `main` and `degradation` suites. Filter by `suite` before calculating an E1 main result. E0's original field `paid_s` and E1's corresponding field denote charged control computation time; their historical column names are unchanged. Equal success totals do not imply equal successful instances. Calls, timing repeats, profiles and workload configurations are not independent rescue missions.

## Recorded case lookup

| Case | Location and meaning |
|---|---|
| E0 successful THR service versus Forward failure | `e0/nominal/dynamic_multi_route/0000/`; original [recorded summaries](data/recorded_summaries.jsonl.gz) and raw records located by [INDEX.csv](data/raw/INDEX.csv) |
| E1 main base 432 | [forecast metadata](data/paper/e1_case_public_forecast_metadata.json), [departure windows](data/paper/e1_case_edge_departure_windows.csv), [recorded outcomes](data/paper/e1_case_recorded_outcomes.csv); all methods' raw prefixes are selected by `--e1-base 432` |

The E1 case records an actual LAND actuator rejection. Its issued forecast and predicted witness are distinct from the realized execution. Extraction commands and case-selection provenance are in [REPRODUCTION.md](REPRODUCTION.md#extract-recorded-executions-and-forecasts) and the historical [paper map](docs/PAPER_MAP.md).

## Manuscripts and later evidence

`paper/` and [docs/PAPER_MAP.md](docs/PAPER_MAP.md) preserve the ICAPS submission and its own figure numbering. The current RAS manuscript is **Planning Rescue Missions for Ground–Air Robots under Dynamic Hazards and Deadlines**; its [public manuscript](paper/ras/Manuscript.pdf) and [Technical Supplement](paper/ras/Technical_Supplement.pdf) are available in this repository.

The RAS topology study covers 18 independent inputs across three graph families and 25/49/100 vertices. All outcomes belong to a separate, complete supplemental attachment. It measures planning calls rather than executed delivery and does not establish a new universal speedup. The complete attachment below includes that study's protocol, full input/result matrix and source hashes separately from v1.0.

## Raw data size and integrity

The raw stream has 32 parts, 50,491 logical files, 1,572,797,851 compressed bytes and 69,224,949,906 logical bytes. A selective extraction still scans all parts. Use [data/raw/INDEX.csv](data/raw/INDEX.csv) to choose a case before extraction. No additional raw download is needed to inspect the tabulated outcomes.

[MANIFEST.json](MANIFEST.json) binds the original scientific trees and key implementations. The controlled-study package additionally supplies [SHA256SUMS](data/compilation_regimes/SHA256SUMS) and [RAW_SOURCE_BINDINGS.json](data/compilation_regimes/RAW_SOURCE_BINDINGS.json). The [published Zenodo archive](https://doi.org/10.5281/zenodo.25796825) retains these files with downloadable-file checksums without rewriting historical evidence.

## Independent RAS topology study

[Complete topology data archive](data/ras-topology/RAS_Supplementary_Data.zip): all 18 inputs, 216 timed calls, 72 separately profiled calls, complete analysis and an independent read-only reconstruction script. This dataset is separate from v1.0 E0/E1 and is not pooled with its results. The archive includes licensing notices and a manifest.

## Independent RAS MCTS budget study

[Complete study guide](data/ras-mcts-budget/README.md) · [Full data and source ZIP](data/ras-mcts-budget/RAS_MCTS_Budget_Data.zip) · [All-condition summary](data/ras-mcts-budget/analysis/summary.csv) · [All 336 episode outcomes](data/ras-mcts-budget/analysis/episodes.csv). The 48 inputs are metadata-selected reused E1 instances, with seven conditions each. All budgets, failures, source bindings, actual simulation counts and raw logs are included. The independent archive also contains a read-only reconstruction of existing E1 joint-success resource comparisons. Neither study is pooled with the original E0/E1 totals.
