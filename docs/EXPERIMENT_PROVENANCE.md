# Experimental source provenance

Release **v1.0** packages the scientific implementations, configurations and evidence without changing the experimental kernels or recorded data. The preceding scientific snapshot is Git tag `paper1-final-freeze-20261206-r2`, commit `0bba7919243f9d7acf96dfb3d3c1cdf2645559c2`. The preceding manuscript snapshot is `12ae644405ef94c78e2d63936bab10a615963e25`.

The implementation identifiers in the experimental records are `thr-v3-admissible-exact-time-v1` (THR), `v1-r2` (independent TD-A*) and `paper1-baselines-v1` (Forward/BM-MCTS-style). They identify experimental history, not separate public releases. Original configuration, source-hash and condition mappings remain unchanged in `configs/e0/freeze.json`, `configs/e1/freeze.json` and the data manifests. R1/R2 remain distinct implementation reference conditions.

## Archived implementation map

# Implementation and experiment map

| Paper component | Frozen implementation |
|---|---|
| THR exact-time energy search, bounds, dominance and incumbent pruning | `planners/thr_v3/planner.py` |
| THR adapter and certificate/status interface | `planners/thr_v3/adapter.py` |
| Public primitive model and time conversion | `planners/thr/model.py` |
| E0 swept departure-window compiler | `planners/thr_v2/windows.py` |
| E1 Direct/Windows compilation and regional hazard predicates | `e1_public/occupancy.py` |
| Independent time-dependent A* | `planners/temporal_astar/search.py` |
| BM-MCTS-style adaptation | `planners/bm_mcts.py` |
| Forward and planner factory | `planners/baselines.py`, `planners/thr/planner.py` |
| Public graph | `planners/thr/graph.py` |
| E0 generator and design | `hybrid_benchmark/benchmark_generator.py`, `hybrid_benchmark/phase8c_study.py` |
| E0 computation-charged episode | `hybrid_benchmark/phase8c_cc_fast.py` |
| E1 generator, seeds and factorial registry | `e1_public/design.py` |
| E1 forecast and execution backend | `e1_public/environment.py` |
| E1 common charged episode and dispatch | `e1_public/runtime.py` |
| E1 controlled method/evaluator injection | `e1_public/methods.py` |
| Primary task metrics | `hybrid_benchmark/benchmark_metrics.py` |

E0 uses internal study `paper1-thr-v3-adoption-v1`; E1 uses `phase9-e1-public-v1`. Their complete original freeze metadata is in `configs/e0/freeze.json` and `configs/e1/freeze.json`. The source mapping in those records identifies the actual frozen files. Administrative coordinators remain in the source snapshot; release entry points call the frozen episode kernels directly and write separate outputs.

## Public and execution information

Planner inputs are immutable public observations. They contain robot state, task parameters, route layout, issued forecast frames and recorded history. The backend owns realized hazards and action outcomes. No release wrapper passes realized-hazard evidence to the planner.

Deadline is an absolute mission time. Forecast coverage is the local issued prediction domain: for E1 it spans 60s from issue. An 18 s mission deadline does not become 60 s because the forecast is longer. Departure-window endpoints are inclusive integer nanoseconds; source threshold and exceptional-boundary fallbacks retain the frozen floating-point arithmetic.

Control costs are measured PREPARATION, FORECAST_ACCESS, PLANNING and DISPATCH intervals, charged as stationary mission holds. Simulation-engine integration and record serialization remain infrastructure. A complete-decision measurement covers the full `decide` call; episode planning time sums its calls.

## Ground-only and historical references

The final E0/E1 Ground-only condition uses the same frozen final THR search core with Ground as its only allowed mode. Earlier THR-v1 Ground-only results belong to earlier studies and are not substituted for this condition. The E0 protocol also retains its two historical reference kernels as distinct registered conditions, alongside final-method component interventions.

## Method labels

- **THR**: E0 `charged-thr_v3`; E1 `THR-Full`.
- **THR-Direct**: E1 same THR search with the Direct evaluator.
- **TD-A*-Windows / TD-A*-Direct**: E1 `TD-Astar-Windows / TD-Astar-Direct`.
- **BM-MCTS-style**: E0 `charged-bm_mcts`; E1 `BM-MCTS-style`.
- **Ground-only THR**: E0 `charged-thr_v3_air_disabled`; E1 `Ground-only-THR`.
