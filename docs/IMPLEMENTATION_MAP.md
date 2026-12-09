# Implementation and experiment map

| Paper component | Implementation module (v1.0) |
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

All modules above are distributed in **v1.0**. Historical study identifiers, source hashes and configuration mappings are preserved in [EXPERIMENT_PROVENANCE.md](EXPERIMENT_PROVENANCE.md).

## Public and execution information

Planner inputs are immutable public observations. They contain robot state, task parameters, route layout, issued forecast frames and recorded history. The backend owns realized hazards and action outcomes. No release wrapper passes realized-hazard evidence to the planner.

Deadline is an absolute mission time. Forecast coverage is the local issued prediction domain: for E1 it spans 60s from issue. An 18 s mission deadline does not become 60 s because the forecast is longer. Departure-window endpoints are inclusive integer nanoseconds; source threshold and exceptional-boundary fallbacks retain the specified floating-point arithmetic.

Control costs are measured PREPARATION, FORECAST_ACCESS, PLANNING and DISPATCH intervals, charged as stationary mission holds. Simulation-engine integration and record serialization remain infrastructure. A complete-decision measurement covers the full `decide` call; episode planning time sums its calls.

## Ground-only and historical references

The final E0/E1 Ground-only condition uses the same THR search core with Ground as its only allowed mode. Earlier THR-v1 Ground-only results belong to earlier studies and are not substituted for this condition. The E0 protocol also retains its two historical reference kernels as distinct reference conditions, alongside final-method component interventions.

## Method labels

- **THR**: E0 `charged-thr_v3`; E1 `THR-Full`.
- **THR-Direct**: E1 same THR search with the Direct evaluator.
- **TD-A*-Windows / TD-A*-Direct**: E1 `TD-Astar-Windows / TD-Astar-Direct`.
- **BM-MCTS-style**: E0 `charged-bm_mcts`; E1 `BM-MCTS-style`.
- **Ground-only THR**: E0 `charged-thr_v3_air_disabled`; E1 `Ground-only-THR`.
