# Paper evidence and figure sources

| Paper evidence | Released files | Reproduction |
|---|---|---|
| E0 nominal/stress main outcomes, all conditions and components | `data/e0/cells.csv`, `data/e0/analysis.json`, `data/paper/all_conditions.csv` | `python3 -m experiments.reproduce_statistics --output outputs/statistics` |
| E0 all 72 stress transition-constrained cases | `data/paper/transition_cut_diagnostic.csv`, `common_failure_resources.json` | Read-only sufficient public-forecast-cut diagnostic and complete recorded endpoints |
| E0 Ground travel/service diagnostic | `data/paper/e0_air_mechanisms.csv` (all 480 instances) | `python3 analysis/e0_ground_bound_counts.py`: 30/75 nominal and 137/170 stress THR-exclusive deliveries exceed the optimistic Ground bound |
| E0 representative task cases | `data/paper/case_catalog.csv`, `case_timeline.csv`, `case_paths.csv`, `representative_cases.json` | Canonical case IDs and complete event locators |
| E1 main / prediction results | `data/e1/episodes.csv`, `methods.csv`, `contrasts.csv`, `terminations.csv`, `subgroups.csv` | Original frozen E1 analyzer invoked by the statistics command |
| Complete-decision work and fees | `data/e1/calls.csv`, `fees.csv`; `data/e0/decisions.csv`, `fees.csv` | All calls including failed episodes |
| Fixed-input timing and clustered summaries | `data/timing/timings.csv`, `aggregate.csv`, `paired.csv`, `clustered-speedup.csv`, `profile-costs.csv` | `python3 -m experiments.reproduce_timing --output outputs/timing` for fresh timings |
| Additional descriptive p90 intervals | `analysis/tail/tail_cluster_bootstrap.py`, `.json`, `.csv` | Included in recorded-statistics command;24 base clusters, 10,000 draws, seed 771119 |
| Figure8 public forecast, departure windows and actual rejected LAND | `data/paper/e1_case_*`; raw cells `e1/main/3024/`–`e1/main/3030/` (THR:3026) | `python3 -m experiments.unpack_raw --e1-base 432 --output outputs/case-0432` |
| Figure9 E1 success, control computation and work | `data/e1/methods.csv`, `calls.csv`, `contrasts.csv`, `episodes.csv` | `figures/plot_paper.py` provides data-driven summary views |
| Fixed-input compiler comparison (Supplement Figure S4) | `data/timing/aggregate.csv`, `paired.csv`, `profile-costs.csv` | Same per-input and base-cluster units as the paper |
| Controlled compilation regimes (main Figure 4, Supplement Table S23 and Figures S5–S7) | `data/compilation_regimes/new/`, `existing/`, `streams/`, `stream-ledger.jsonl` | 240 paired workloads on eight reused instances; 41,568 matching predicate pairs (83,136 calls across both evaluators). `analyze.py` reconstructs the 30-cell matrix and cost model from retained streams. Query streams are distinct from closed-loop missions. |
| Compiler construction, storage and query costs (main Section 4.3; Supplement Section 3.7) | `planners/thr_v2/windows.py`, `e1_public/occupancy.py`, `planners/thr/model.py` | Grouped requirements, shared frame masks, run construction, two-pointer intersection, verified boundaries, binary-search membership and Direct fallback |
| Fixed-input cache-hit and expansion rank correlations | `data/compilation_regimes/existing/associations.csv`, `paired_features.csv` | Spearman correlations with paired Direct/Windows speedup over all 72 inputs per searcher; 24 independent instances |
| E1 closed-loop window demand and planning time | `data/compilation_regimes/existing/closed_loop_demand.csv`, `data/e1/episodes.csv` | Existing call-level occupancy demand paired with Supplement Table S12 episode planning time |

## Publication artwork

`figures/assets/` retains the supplied final artwork in its original formats:

- Figures1–3: task, planning architecture and departure-window construction. The current main-paper Figure 1 is the vector `Figure3_Departure_Windows.pdf`, with editable SVG and high-resolution raster exports.
- Figures4–7: recorded E0 case, main outcomes, component controls and endpoint semantics. The current main-paper Figure 2 is the vector `Figure5_Main_Results.pdf`.
- Figure8: `Figure8_E1_ICAPS_Main.svg/.pdf` and `Figure8_E1_Full_Supplement.svg/.pdf`.
- Figures9–11: `Figure9_E1_ICAPS_Refined.svg/.pdf`, `Figure10_E1_ICAPS_Refined.svg/.pdf`, and the current main-paper mechanism Figure 4 `Figure11_Compilation_Regimes.svg/.pdf`.
- Controlled-study Supplement figures: `Compilation_Controlled_Query_Refresh`, `Compilation_Cost_Accounting`, and `Compilation_Existing_Load_Reuse` in PDF/SVG.

The Figure8 (both layouts), Figure9, Figure10 and new vector publication PDFs use text outlines where needed; their SVGs retain editable text. The outlined PDFs preserve vector geometry without rasterizing the figures.

These are the final publication assets. The plot command generates numeric summary views from the released CSVs; it does not raster-trace the supplied artwork. The original E1 plotting implementation is `e1_public/materials.py`. Figure8 depicts the initial issued forecast and overlays the actual recorded execution outcome; its predicted witness remains distinct from realized future truth. Figure9 call counts are not episode sample sizes. Figure10 paired median differences are computed within pairs rather than as differences between marginal medians.

The ICAPS main paper and technical supplement are in `paper/`. All figure assets referenced by their LaTeX are included. The released source directory contains the ICAPS manuscript and its corresponding supplement.

The main paper includes the existing E1 deadline-index breakdown from `data/e1/subgroups.csv` (Supplement Table S16). Figure1 uses the departure-window construction asset; Supplement8.2 gives its integer-endpoint conversion. The former fixed-input Figure10 is now Supplement Figure S4; main Figure4 combines fixed-input demand with the new repeated-query regime.

## Recorded E0 execution case

The recorded nominal case is `dynamic_multi_route/0000`, the first of 14 cases with THR delivery, Forward failure and differing executed macro sequences. This is a separate illustration category from Supplement Table S22's case catalog. `data/recorded_summaries.jsonl.gz` contains the `e0` records at `nominal/dynamic_multi_route/0000/charged-thr_v3` and `.../charged-forward`: THR service completes at 17.154393312 s; Forward ends at `dispatch_deadline` at 15.825337843 s. `data/raw/INDEX.csv` locates their full event/public-input records under `e0/nominal/dynamic_multi_route/0000/`.

```bash
python3 -m experiments.unpack_raw --prefix e0/nominal/dynamic_multi_route/0000/ \
  --output outputs/e0-recorded-case
```

Publication labels use THR and TD-A*; recorded condition identifiers remain in the CSVs and implementation map. Complete-decision latency names the same metric in the manuscripts and vector plots.

The Ground-bound CSV is the original frozen E0 `analysis/air-mechanisms.csv`, supplied verbatim. `pairing == full_only` selects the THR/Ground-only discordant deliveries; the deadline indicator is evaluated at THR's first public observation using a hazard-ignoring Ground shortest-time relaxation including service. Each canonical instance ID maps to the manifest, public inputs and events through `data/raw/INDEX.csv`.

The manuscripts call the sum of preparation, forecast access, complete planning and dispatch **control computation time**. Original fields such as `paid_s`, paid fee nanoseconds and recorded paid-time timelines retain their data identifiers.

The controlled stream timer starts after public-input loading and action preparation. It includes evaluator initialization, window construction, queries, forecast replacement, and loop/guard overhead under a 5 s stream budget. Shared preparation durations were not separately recorded. Main Figure4 uses symmetric-log axes on the fixed-input panel and discrete tested counts (1, 8, 32) in the controlled panel.

The current Figure 4 export preserves all fixed-input observations and the three controlled-query median gains/IQR. Rebuild it with `paper/source/analysis/rebuild_mechanism_figure.sh`; its evidence files and dependency requirements are documented alongside that script.

The final main-paper Figure 1 combines a schematic rescue task with the sampled-requirement and departure-window panels. Rebuild it using `paper/source/analysis/rebuild_windows_figure.sh`. The task panel contains no measured outcome or timing; its purpose is to explain why motion, landing and Ground service must be planned together.
