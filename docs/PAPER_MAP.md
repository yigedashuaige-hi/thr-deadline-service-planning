# Paper evidence and figure sources

| Paper evidence | Released files | Reproduction |
|---|---|---|
| E0 nominal/stress main outcomes, all conditions and components | `data/e0/cells.csv`, `data/e0/analysis.json`, `data/paper/all_conditions.csv` | `python3 -m experiments.reproduce_statistics --output outputs/statistics` |
| E0 all 72 stress transition-constrained cases | `data/paper/transition_cut_diagnostic.csv`, `common_failure_resources.json` | Read-only sufficient public-forecast-cut diagnostic and complete recorded endpoints |
| E0 Ground travel/service bound in RAS Section 7.1 | `data/paper/e0_air_mechanisms.csv` (all 480 instances) | `python3 analysis/e0_ground_bound_counts.py`: 30/75 nominal and 137/170 stress THR-exclusive deliveries exceed the optimistic Ground bound |
| E0 representative task cases | `data/paper/case_catalog.csv`, `case_timeline.csv`, `case_paths.csv`, `representative_cases.json` | Canonical case IDs and complete event locators |
| E1 main / prediction results | `data/e1/episodes.csv`, `methods.csv`, `contrasts.csv`, `terminations.csv`, `subgroups.csv` | Original frozen E1 analyzer invoked by the statistics command |
| Complete-decision work and fees | `data/e1/calls.csv`, `fees.csv`; `data/e0/decisions.csv`, `fees.csv` | All calls including failed episodes |
| Fixed-input timing and clustered summaries | `data/timing/timings.csv`, `aggregate.csv`, `paired.csv`, `clustered-speedup.csv`, `profile-costs.csv` | `python3 -m experiments.reproduce_timing --output outputs/timing` for fresh timings |
| Additional descriptive p90 intervals | `analysis/tail/tail_cluster_bootstrap.py`, `.json`, `.csv` | Included in recorded-statistics command;24 base clusters, 10,000 draws, seed 771119 |
| Figure8 public forecast, departure windows and actual rejected LAND | `data/paper/e1_case_*`; raw cells `e1/main/3024/`–`e1/main/3030/` (THR:3026) | `python3 -m experiments.unpack_raw --e1-base 432 --output outputs/case-0432` |
| Figure9 E1 success, control computation and work | `data/e1/methods.csv`, `calls.csv`, `contrasts.csv`, `episodes.csv` | `figures/plot_paper.py` provides data-driven summary views |
| Figure10 reusable window mechanism | `data/timing/aggregate.csv`, `paired.csv`, `profile-costs.csv` | Same per-input and base-cluster units as the paper |

## Publication artwork

`figures/assets/` retains the supplied final artwork in its original formats:

- Figures1–3: task, planning architecture and departure-window construction.
- Figures4–7: recorded E0 case, main outcomes, component controls and endpoint semantics.
- Figure8: `Figure8_E1_ICAPS_Main.svg/.pdf` and `Figure8_E1_Full_Supplement.svg/.pdf`.
- Figures9–10: `Figure9_E1_ICAPS_Refined.svg/.pdf` and `Figure10_E1_ICAPS_Refined.svg/.pdf`.

The Figure8 (both layouts), Figure9 and Figure10 publication PDFs use vector text outlines; their original SVGs retain editable text. The outlined PDFs preserve vector geometry without rasterizing the figures.

These are the final publication assets. The plot command generates numeric summary views from the released CSVs; it does not raster-trace the supplied artwork. The original E1 plotting implementation is `e1_public/materials.py`. Figure8 depicts the initial issued forecast and overlays the actual recorded execution outcome; its predicted witness remains distinct from realized future truth. Figure9 call counts are not episode sample sizes. Figure10 paired median differences are computed within pairs rather than as differences between marginal medians.

The ICAPS main paper and technical supplement are in `paper/`. All figure assets referenced by their LaTeX are included. The RAS alternative remains an internal alternative manuscript; both drafts use the same underlying evidence.

The main paper includes the existing E1 deadline-index breakdown from `data/e1/subgroups.csv` (Supplement Table S16). Figure1 uses the departure-window construction asset; Supplement8.2 gives its integer-endpoint conversion. Figure10 uses complete-decision latency for the fixed-input timing metric.

## Recorded E0 illustration in the RAS alternative

RAS Figure4 uses nominal `dynamic_multi_route/0000`, the first of 14 cases with THR delivery, Forward failure and differing executed macro sequences. This is a separate illustration category from Supplement Table S22's case catalog. `data/recorded_summaries.jsonl.gz` contains the `e0` records at `nominal/dynamic_multi_route/0000/charged-thr_v3` and `.../charged-forward`: THR service completes at 17.154393312 s; Forward ends at `dispatch_deadline` at 15.825337843 s. `data/raw/INDEX.csv` locates their full event/public-input records under `e0/nominal/dynamic_multi_route/0000/`.

```bash
python3 -m experiments.unpack_raw --prefix e0/nominal/dynamic_multi_route/0000/ \
  --output outputs/e0-recorded-case
```

Publication labels use THR and TD-A*; recorded condition identifiers remain in the CSVs and implementation map. Complete-decision latency names the same metric in the manuscripts and vector plots.

The Ground-bound CSV is the original frozen E0 `analysis/air-mechanisms.csv`, supplied verbatim. `pairing == full_only` selects the THR/Ground-only discordant deliveries; the deadline indicator is evaluated at THR's first public observation using a hazard-ignoring Ground shortest-time relaxation including service. Each canonical instance ID maps to the manifest, public inputs and events through `data/raw/INDEX.csv`.

The manuscripts call the sum of preparation, forecast access, complete planning and dispatch **control computation time**. Original fields such as `paid_s`, paid fee nanoseconds and recorded paid-time timelines retain their data identifiers.
