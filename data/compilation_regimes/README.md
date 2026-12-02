# Reproduction and data guide

Study: `paper1-compilation-regimes-v1` (2026-12-01). Start with [RESULTS.md](RESULTS.md), then `PROTOCOL.md`. Three figures and their captions are in `figures/`; `ENGLISH_MATERIAL.md` is optional manuscript-ready material, not an edit to a manuscript.

## Reconstruct from retained raw

From the rescue_hybrid_research project root, in the frozen standard image:

```bash
bash scripts/dev_container.sh python3 -c 'import runpy;runpy.run_path("results/paper1-compilation-regimes-v1/analyze.py",run_name="__main__")'
bash scripts/dev_container.sh python3 -c 'import runpy,sys;sys.argv=["analyze.py","--new"];runpy.run_path("results/paper1-compilation-regimes-v1/analyze.py",run_name="__main__")'
bash scripts/dev_container.sh python3 -c 'import runpy,sys;sys.argv=["analyze.py","--demand"];runpy.run_path("results/paper1-compilation-regimes-v1/analyze.py",run_name="__main__")'
bash scripts/dev_container.sh python3 -c 'import runpy;runpy.run_path("results/paper1-compilation-regimes-v1/materials.py",run_name="__main__");runpy.run_path("results/paper1-compilation-regimes-v1/review.py",run_name="__main__")'
```

These commands reconstruct analysis/figures and check original source/input hashes, raw answers and clock arithmetic. They do not call a planner, simulator or new measurement. Existing analyses need the retained Phase9 mechanism raw; closed-loop demand uses the retained Phase9 `analysis/calls.csv`. Their exact paths and hashes are recorded in `freeze.json`, `RAW_SOURCE_BINDINGS.json` and `existing/closed_loop_demand_source.json`. The ZIP includes all new raw and tables, but does not duplicate original Phase9 assets or Docker layers.

The original measurement entry point is `streams.py freeze` followed by `streams.py run`; **do not execute it over this completed study**. It uses exclusive creation and refuses a restart. A genuinely new timing replication needs a new study identity/protocol/output location; changing that location does not create independent scene samples. It would remain an exposed-input mechanism replication.

## Files and statistical units

|Files|Use and important fields|
|---|---|
|`existing/paired_features.csv`|144 rows: 72 fixed inputs × two searchers. `input`, `base`, `prefix_time_s` identify nested samples; `direct_ms`, `windows_ms` are medians of three timings; `gain_ms=direct_ms-windows_ms`, `speedup=direct_ms/windows_ms`. Work, cache, geometry and profile fields retain original units.|
|`existing/groups.csv`, `associations.csv`, `analysis.json`|Exposed subgroup summaries, rank associations, base-cluster descriptive uncertainty. Upper group is strictly >17 expansions (16 inputs, not 18 because of ties). No registered primary claim.|
|`existing/closed_loop_demand.csv`|Four existing E1 method conditions; summed call counts and nested build-time shares. Later inputs differ between methods, so not paired compute interventions.|
|`new/paired_streams.csv`|240 workload rows, each containing three uninstrumented Direct/Windows pairs. `queries`, `unique`, `family`, `refresh`, `arithmetic` define the intervention; result/cap/fallback/build counters are retained.|
|`new/disjoint_costs.csv`|480 separate instrumented streams; stage components in ms sum to `instrumented_total_ms`. `query_nonbuild_ms` excludes nested builds; loop/guard/bookkeeping is a residual, not an unexplained deleted cost.|
|`new/query_measurements.csv`|Per-query instrumented observations, result, forecast phase and cost; repeated calls are not independent scenes.|
|`new/calibration.csv`, `heldout_cost_predictions.csv`|24 N8/U1 stable instrumented calibration pairs, then 192 other canonical workload predictions evaluated against separate uninstrumented medians. Held conditions reuse the same exposed bases; not independent validation scenes.|
|`new/regimes.csv`, `analysis.json`|Complete descriptive regime summaries across eight reused bases, including losses, refresh and fallback arms.|
|`streams/*.json`, `stream-ledger.jsonl`|All 1,920 raw streams and 3,840 start/close events. Query answers, source metadata, counts, errors and timing preserved.|
|`freeze.json`|133 premeasurement protocol/source/input bindings; includes original frozen source bindings.|
|`RAW_SOURCE_BINDINGS.json`, `REVIEW.json`|3,072 original/new raw hashes; same-executor deterministic numerical/arithmetic check. This is not an independent human/agent scientific review.|

Missing witness geometry and preparation timers are blank/UNKNOWN, not zero. Stage cost has no implication of mission cost admission or physical success time. Predictive errors and losses remain in the complete tables. Original E0/E1 runs, planner code, manuscript and all HF/Phase8A records are unchanged.

## Interpretation boundaries

- Independent units in existing fixed inputs: 24 bases, with three public observation times each. New controlled workloads: eight **reused exposed** bases, 240 configurations; 1,920 streams are not 1,920 scenes.
- Distinct-action count also changes the literal action mixture. Forecast replacement changes predicates and resets both evaluators' caches. Topology and scale are coupled in the selected eight bases.
- All 83,136 actual `feasible()` invocations agree between conditions; no 5s caps or unexpected measurement errors. This validates tested predicate sequences, not every possible future input.
- Input-load/shared-preparation wall timers requested by the protocol were omitted. They remain UNKNOWN. No retrospective repair of that omission or complete cold-start claim.
- No new rescue-success, MCTS-budget, physics or formal performance experiment. The useful conclusion is conditional amortization, portable across THR and independent TD-A*.

## Figure reproduction checks

`materials.py` exports PDF/SVG and 300-dpi PNG previews without altering original Paper1 images. `figures/CAPTIONS.md` specifies units, sample structure and limitations; `figures/SOURCES.json` binds numerical tables. Static preflight is `figures/figure-source-check.json`; actual PDF text is checked in `figures/pdf-text-audit.json`. PNG is a preview, vector files are the paper source; TIFF is unnecessary for this mechanism handoff.
