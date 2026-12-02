# Departure-window compilation regimes

**COMPLETE — mechanism supplement, not a delivery experiment.**

No original E0/E1 protocol/result, frozen planner or manuscript was modified. No new mission, physics world, MCTS budget sweep or review agent.

## Existing exposed evidence

|Searcher|Group|Inputs / bases|Median queries|Median gain ms|Median speedup|Windows faster|All three repeats faster|
|---|---|---:|---:|---:|---:|---:|---:|
|THR|all|72/24|10.0|-0.084|0.993|30|23|
|THR|no_occupancy|16/8|0.0|0.007|1.001|8|2|
|THR|lower_75pct|56/23|10.0|-14.953|0.721|17|11|
|THR|upper_25pct|16/12|90.0|97.063|1.645|13|12|
|TD-Astar|all|72/24|10.0|-0.094|0.992|32|26|
|TD-Astar|no_occupancy|16/8|0.0|0.021|1.002|10|5|
|TD-Astar|lower_75pct|56/23|10.0|-14.977|0.725|19|14|
|TD-Astar|upper_25pct|16/12|90.0|96.782|1.631|13|12|

The >17-expansion group is an exposed, tied upper-quartile subgroup:16inputs, not a registered primary. Its association does not isolate query reuse from unique builds or geometry. All72inputs remain in the overall analysis. Cache-hit rank association is stronger than raw expansion association, while returned-path complexity is a weak proxy for examined occupancy. No old within-decision refresh or fallback occurred. TD records path tokens but not full swept witness geometry; that missing field is not zero.

## Controlled occupancy streams

All240paired workloads completed:1440uninstrumented streams plus480separate instrumented streams over8reused public bases. Actual predicate invocations=83136; cap streams=0; noncap predicate mismatches=0. These are controlled query sequences, not new independent scenes or rescue outcomes.

|Family|Queries|Distinct actions|Refresh|Arithmetic|Median gain ms|Median speedup|Wins /8|All-repeat wins|
|---|---:|---:|---|---|---:|---:|---:|---:|
|long_ground|1|1|False|canonical|-26.780|0.407|0|0|
|long_ground|8|1|False|canonical|89.807|3.219|8|8|
|long_ground|8|1|True|canonical|48.502|1.508|6|5|
|long_ground|32|1|False|canonical|475.677|12.169|8|8|
|long_ground|32|1|False|fractional_nextafter|12.597|1.039|5|1|
|long_ground|32|1|True|canonical|373.352|5.937|8|8|
|long_ground|32|4|False|canonical|214.476|3.452|8|8|
|long_ground|32|4|True|canonical|155.279|1.870|7|6|
|long_ground|128|4|False|canonical|1131.091|11.765|8|8|
|long_ground|128|4|True|canonical|1071.336|6.769|8|8|
|short_ground|1|1|False|canonical|-4.951|0.330|0|0|
|short_ground|8|1|False|canonical|6.964|2.404|8|8|
|short_ground|8|1|True|canonical|5.144|1.456|8|7|
|short_ground|32|1|False|canonical|40.837|8.946|8|8|
|short_ground|32|1|False|fractional_nextafter|-2.158|0.964|3|0|
|short_ground|32|1|True|canonical|48.048|4.787|8|8|
|short_ground|32|4|False|canonical|40.454|3.333|8|8|
|short_ground|32|4|True|canonical|29.361|1.830|8|7|
|short_ground|128|4|False|canonical|184.714|11.061|8|8|
|short_ground|128|4|True|canonical|208.608|6.871|8|8|
|vertical|1|1|False|canonical|1.096|1.283|8|7|
|vertical|8|1|False|canonical|33.309|9.754|8|8|
|vertical|8|1|True|canonical|39.746|5.307|8|8|
|vertical|32|1|False|canonical|134.468|38.298|8|8|
|vertical|32|1|False|fractional_nextafter|-2.036|0.986|3|2|
|vertical|32|1|True|canonical|144.713|19.061|8|8|
|vertical|32|4|False|canonical|117.850|11.557|8|8|
|vertical|32|4|True|canonical|125.613|6.409|8|8|
|vertical|128|4|False|canonical|522.170|43.459|8|8|
|vertical|128|4|True|canonical|583.035|24.602|8|8|

## Cost model and attribution

For an epoch e, useful cost balance is sum over actual queries of their Direct costs, versus initial/refresh builds plus each compiled lookup/fallback and cache-lifecycle costs. The simple N*Cq versus B+N*L+R form assumes representative per-query costs and does not make them constant across all actions or forecasts. N alone is insufficient: number of distinct actions, frame-mask sharing, early rejection, refresh cadence and fallback arithmetic also matter.

Calibration uses24separate instrumented N8/U1/stable workloads, then predicts192other canonical workloads against uninstrumented timing repeats. Sign accuracy=95.8%; MAE=175.721ms; median absolute error=23.995ms. This is a held-condition diagnostic of a simple cost approximation, not a universal break-even bound; no empirical padding was fitted.

Disjoint stage tables reconcile initial constructor/build, refresh constructor/rebuild, nonbuild queries and loop/guard/bookkeeping to instrumented total. The inner build time is not added to outer feasible twice. Forecast issuer CPU is not measured here: refresh cost means applying an already issued observation and losing evaluator caches. Loading/assets/imports are fixed-input preparation outside these timers, so no deployment cold-start claim follows. Canonical and nextafter probes are not equally representative of actual solver arithmetic; old canonical records had zero fallback.

## What the evidence supports

- Compilation is a portable amortization mechanism, shared by THR and independent TD-A*. It does not reduce search labels by itself.
- Repeated expensive occupancy checks within a retained forecast/action cache can amortize construction; short/early-reject searches, many new actions, refresh and Direct fallback can remove that benefit. Consult every cell of the regime table rather than assume monotonic gains.
- The exposed high-expansion subgroup is explanatory evidence, not a new confirmatory success result. Prior overall paired speedup and tail-p90 uncertainty remain unchanged; the original tail intervals span zero.
- No universal query-count threshold, mission-delivery improvement, or THR-exclusive search advantage is established. MCTS budget sensitivity is deferred because it addresses a different question.

## Reproduce and sources

From project root, use the original fixed Docker via scripts/dev_container.sh. New measurement is exclusive and refuses restart: streams.py freeze, then streams.py run. Do not rerun an existing ledger. For completed raw, run analyze.py --new and materials.py; existing-data reconstruction is analyze.py. Use python3 -c with runpy and add this result directory to sys.path. Complete protocol/source/input bindings are in freeze.json; raw answer sequences and every stream cost are in streams/. Existing correlations, groups and profile costs are in existing/; all new pairs, stage components, queries, calibration and predictions are in new/. No old study is re-labelled.

Scientific limits:8exposed bases; no unseen-scene inference; topology/scale coupled in query subset; profiles and instrumented stage calls differ from primary uninstrumented timing. Changes in U also change the actual action mix. The operator is feasible(), not a complete planner or onboard controller.

## Concrete break-even conditions and counterexamples

For the same long-Ground action and no refresh, one query loses on all8bases (median gain −26.780ms), while8queries win on all8 (median speedup3.219). At32queries/U1 the median speedup is12.169; switching to4distinct actions reduces it to3.452. For long-Ground N8/U1, one refresh reduces the median speedup to1.508 and retains2of8losses. Vertical actions can already benefit on one query; construction need not always lose at low N.

The forced nextafter arm bypasses compilation: all3families have32general fallbacks per workload, zero edge builds, and sample median speedups near1(shortGround.964,longGround1.039,vertical.986). It demonstrates a fallback mechanism, not its prevalence in real search; old72input records had zero fallback.

The largest constant-cost model counterexample is long-Ground base11,N128/U4,no refresh: predicted gain5193.412ms versus observed1131.468ms. Calibration uses the35.545s longest edge; the4-action mix also includes6.755s edges. Treating all queries as that first expensive action exaggerates amortization. For U1held conditions MAE=33.519ms versus317.924ms for U4. Thus high directional accuracy does not validate numerical cost bounds or a universal query threshold.

Refresh is not a pure isolated cache reset: the replacement snapshot changes predicates and also clears Direct caches. Absolute gain can increase even while Direct/Windows speedup falls. Individual phase counters and answer sequences expose this, so the report makes no blanket claim that refresh always reduces absolute savings.

Implementation deviation: the frozen protocol requested separate input-load/edge-preparation wall metadata, but the measurement script did not retain those timers. Those shared fixed-input preparation times are therefore UNKNOWN, not zero or reconstructed after the fact. They sit outside both conditions and do not alter the declared occupancy-stream comparison; no full cold-start or complete mission-cost claim is made. This limitation is preserved rather than retroactively editing the frozen protocol.

## Existing E1 closed-loop query demand

Read-only aggregation of the already audited E1 call table; this is not a new mission run or paired fixed-input intervention. Later observations differ between methods. Build time is nested inside complete-decide time and is not added to it.

|Method|Decide calls|Occupancy calls|Window hits|Calls without hits|Build / complete-decide time|
|---|---:|---:|---:|---:|---:|
|THR-Full|2782|83422|41930|1971|85.69%|
|TD-Astar-Windows|2783|82806|41401|1973|85.78%|

Windows build cost occupies approximately 85.7% of summed complete-decide wall time for each searcher, while about70.8%of their calls have no window-cache hit. This explains why aggregate construction overhead and localized high-reuse benefits coexist. All recorded general/boundary fallbacks are zero. Direct THR and TD-A* instead recorded 7,228,693 and 7,323,594 Forecast.query calls; these are lower-level queries, not equivalent units to feasible() calls. The measured fallback stress arm establishes a possible cost mechanism, not its frequency in these missions. Source and aggregation binding:existing/closed_loop_demand_source.json.
