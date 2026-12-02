# Departure-window compilation regimes: bounded mechanism supplement

Study `paper1-compilation-regimes-v1`,2026-12-01 Asia/Shanghai. Independent protocol/results; no E0/E1 formal rerun, mission episode, Gazebo, Phase8A, algorithm change or manuscript edit. No MCTS sensitivity run: budget tuning does not identify the compiler's build/reuse mechanism and remains outside this bounded question.

## Existing evidence (exposed, exploratory)

Read all864Phase9 fixed-input timings and288profiles, with72inputs nested in24bases. Preserve original decisions, caps and estimates. Join exact occupancy counts and returned-witness complexity; the witness is not all examined actions. Describe both within-input and marginal times, without conflating them. Rank associations and upper-quartile expansion summaries are post-hoc; no new registered significance claim. Intervals resample24base clusters, retaining the three input times and both searchers together. Existing tail-p90 intervals crossing zero remain disclosed. Instrumented profiles are not uninstrumented timing replicates.

Profile accounting uses outermost `feasible` cumulative cost only. Inclusive `_build` cost is nested within Windows feasible; its subtraction yields non-build wrapper/lookup/fallback cost. Query/geometry cumulative costs are diagnostic subcomponents and are never added again. No old Direct fallback or within-decision refresh was observed; neither is assigned zero future cost.

## Why bounded new measurements are needed

Old records confound unique swept-action builds, query count, search size and geometry. They have no actual refresh events and no fallback cases. They cannot identify their costs or establish a universal query break-even threshold. New occupancy streams manipulate demand/lifecycle while keeping literal public inputs, nominal actions, query order and all predicates identical. No searcher is rerun: existing data already verifies THR/TD-A* paths and expansions; new streams test only the shared compilation mechanism.

## Frozen query design

Use exposed public assets from Phase9, not fresh scenes: bases0,5,6,11,12,17,18,23 (all four categories, parallel scale1 and ladder scale3; topology/scale are coupled, so no isolated scale-effect claim). For each base retain recorded public observations at0s and6s. No backend, hazard advance, future truth or seed is accessed. Query sequence begins6.25s with1/128s increments, all within common whole-action forecast coverage. Future query labels are hypothetical predicate probes, not WAIT actions or executable paths.

Premeasurement coverage correction: the original proposed12.25s/1\/32s schedule failed a public-input coverage assertion for base17's52.026s longest edge. No measurement or freeze existed. Retain that preformal failure log; the revised6.25s/1\/128s schedule covers every original edge and base. No difficult action or scenario is deleted, and no horizon is enlarged.

Three action families: four shortest Ground MOVE edges, four longest Ground MOVE edges, four shortest vertical TAKEOFF/LAND edges, sorted by duration/name/mode. All literal estimated objects are retained. Canonical demand pairs(Nqueries,Udistinct)=(1,1),(8,1),(32,1),(32,4),(128,4). Cycle through the firstUobjects. Multiple distinct actions change action mix as well as U; record all durations and occupancy sample counts, and make conditional rather than pure-U causal claims. No identity-only clones.

Lifecycle is one immutable forecast, or one actual public forecast replacement halfway (0s snapshot→6s snapshot). New evaluator/caches on replacement for **both** conditions. N=1 has no duplicate refresh arm. Same query labels, edges and version sequence in Direct and Windows. An additional32-query,U1,no-refresh arm uses `nextafter` departures to exercise the frozen general Direct fallback. This is a declared numerical stress intervention, not an observed search-query frequency estimate. Boundary fallbacks are reported only when actually encountered; their absence does not validate an unmeasured cost.

Total8bases×3families×10workloads=240paired workloads. Three fresh-cache uninstrumented repetitions×two conditions=1440streams; separate one instrumented pair=480streams. All streams serial within one standard fixed-image process, balanced Direct/Windows order by workload/repetition. Inputs/imports loaded before timing as a declared fixed-input experiment, not deployment cold-start. Edge construction/load wall costs are reported separately in freeze/start metadata. No free preparation claim for mission use. New evaluator construction, version replacement, queries, loop and guard overhead are inside each measured stream. Each stream has original5s wall guard; caps remain UNKNOWN and are retained, never replaced. No state budget is changed; no search is invoked.

Instrumentation is a separate call that wraps `_build` and each feasible query. Its disjoint parts are initial constructor, initial-build, refresh constructor, refresh-build, query non-build, residual loop/guard/bookkeeping. Build does not get added to total query time twice. Instrumentation overhead is excluded from primary timing by using separate calls, not by subtracting an empirical constant. Output includes exact boolean/None result sequences, per-phase cache counts, raw timing and all failures.

## Cost-model checks and analysis fixed before collection

The paper's explanatory model is Cdirect≈N*Cq and Cwindows≈B+N*L+R, where R owns later rebuilds and L includes fallbacks. Extend accounting with constructor and loop overhead when measuring whole streams. Report arithmetic reconciliation separately from predictive validation: a timing identity is not a predictive model.

Use canonical,N8,U1,immutable instrumented calls as calibration for each base/family: Cq=meanDirect-query cost, L=meanWindows nonbuild-query cost, B=its first build, constructor difference=measured initWindows−initDirect. Predict other canonical workloads with initial/rebuild count U per phase, same coefficient B, and Nqueries; evaluate against the three **uninstrumented** repeats. Calibration is separate instrumented data, not fitted to each target's outcome. Report all errors and sign accuracy; add no empirical padding and do not fit a favorable threshold. This deliberately simple model may fail because early rejection, shared cell masks, heterogeneous actions and forecast versions change costs. Its limits are a result.

Report all groupings/families/arithmetic/lifecycle arms, including losses. New stream statistics are descriptive over8exposed bases; input repetitions are not new independent scenes. Existing-data associations remain post-hoc. No inferential pooling with E0/E1 delivery samples, no power claim for8bases, no claims about success-rate improvement. Compare no-refresh/refresh by literal workload pair, and fallback/canonical at N32,U1. Source freeze binds protocol, stream code, tests, original114source bindings and16public-input assets before first new measurement. Mismatch between noncap Direct/Windows results stops study and retains raw; source changes and unexpected exceptions stop without replacement. Bounded attempt counts, no optional sample expansion.

## Deliverables

One RESULTS.md, complete CSV/JSON/raw ledger, reconstruction scripts, figuresPDF/SVG/PNG and concise English material. Leave original protocols, results, publication source, Paper1 manuscript, previous image assets and all HF evidence unchanged. Final claim distinguishes covariance, controlled predicate costs, accounting and model prediction.
