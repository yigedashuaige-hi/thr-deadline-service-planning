# Phase8C — THR-v3 final adoption and ablation

Study: `paper1-thr-v3-adoption-v1`. Independent FAST-only research, authorized
maximum 480 fresh paired bases / 4320 method-condition cells. Physics=0.
Protocol defined before development; final formal freeze is `freeze.json` and
its source archive, produced only after all preformal gates pass.

## Question and immutable scope

Does frozen v3's bounded search improve stress completion versus v2, and do its
version-consistent nominal deadline and Air mechanisms support Paper1 adoption?
All prior evidence stays at its original identity. Current Paper1 remains v2.
Phase8A NOT_CERTIFIED, Transport UNKNOWN and Paper2/SECF remain separate.

Nine fixed conditions, all computation-charged FAST:
1. frozen THR-v1 (`thr`, paper1-baselines-v1);
2. frozen THR-v2 (`thr-v2-exact-windows-v1`);
3. frozen THR-v3 (`thr-v3-admissible-exact-time-v1`);
4. frozen Forward (internal arrival-time control);
5. frozen BM-MCTS adaptation (256 simulations, depth64, seed1729 and all old parameters);
6. `thr-v3-air-disabled-v1` (same frozen core; modes=GROUND only);
7. v3 no exact-time dominance;
8. v3 no reverse time/energy bounds;
9. v3 no incumbent pruning.

No tuning on new formal outcomes. Baseline implementations, graph/generator v2,
thresholds, deadline, energy/reserve, exact swept occupancy and Ground stationary
service remain unchanged. Each applicable deterministic condition retains3000
algorithm-specific expansions; BM-MCTS retains its original sampling budget.
All conditions have5s cooperative complete-decide emergency cap and64 macros.
An interrupted search returns UNKNOWN, never an uncompleted incumbent witness.

## Interventions and correctness

`METHOD.md` and `ablation-source.diff` give exact changes. Full v3 and Air-disabled
invoke the frozen core directly. Component interventions share a copied search
body with three explicit switches. All-enabled copy is regression-checked against
frozen v3 result and work. No-dominance uses unique prefix ids and independent
path ownership, not hidden exact-key overwrite. No-bounds skips both reverse
Dijkstra calls and unreachable/time/energy lower bounds (hT=hE=0); hard arrival
by deadline remains. No-incumbent disables both bound-based skips, retaining final
complete-witness objective and tie selection. Complete uncapped, fully covered
solutions retain the same exact objective. Reduced pruning may conservatively
encounter more uncovered branches, so UNKNOWN traces need not be identical.
No-dominance's unique_labels counts prefix ids, not unique physical states.

Finite small-graph exhaustive tests use independent rational cost accumulation,
nonzero ns roots, both modes, time-dependent windows and ties. Directed tests
cover partial/zero SERVICE, Float/EPS admission, deadline and window boundaries,
forecast invalidation/horizon, post-incumbent cap/timeout, truth isolation and
failure-first persistence. These are scoped software evidence, not global proofs.

## Inputs, independent namespaces and assignment

`hybrid_benchmark/phase8c_study.py` is the complete deterministic enumeration.
Development:8 new bases (2/family, both topologies, scales1/3), each9 conditions,
72 episodes, separate stream base140,000,000. Fixed one attempt per cell. Development
failures are retained; implementation faults stop and are investigated before freeze.

Formal:192 nominal (48/family),288 stress (72/family), four benchmark families,
both topologies; all mission-window categories balanced. Nominal scale1; stress
scales2/3 balanced. For family index f, local index i, stream j=0..3:
`seed = S + 10000*f + 4*i + j`; S=150,000,000 nominal,160,000,000 stress.
Topology=i%2; mission_window=(i//2)%3; stress scale=2+(i//6)%2.
All4 stream seeds unique, disjoint from previous registries/studies/HF manifests.
Generator semantics are unchanged; unique seeded entries are not guaranteed to
have unique discrete map shapes. Every base uses all9 conditions with identical
registry, generated scenario, public graph and initial immutable forecast.
Future forecast/actuator histories can differ because actual paid time differs.

Serial run order: frozen condition list left-rotated by global base index mod9.
Every base includes all methods, with balanced positions (exact over each stress
family, within one count elsewhere). One fresh process per cell; no concurrent
planner or invasive profiling. Standard Docker image:
`sha256:bfccb67d3ec25092f63e3cf743062a3319e11a42e21e34b6d2dbaaca44a57c22`.
Host CPU/affinity/cgroup/memory are saved before first formal call.

## Charged clock and failure semantics

Unchanged `cc-fast-control-wall-v1` accounting: PREPARATION, FORECAST_ACCESS,
PLANNING and DISPATCH measured integer ns are paid as stationary holds, consume
mission deadline/energy and advance hazard/issued forecasts. Complete decide
includes all graph/bound/window work. No free service during fee holds.
Runtime integration, automatic forecast engine CPU, serialization/logging and
atomic membership reads remain declared experiment-infrastructure exclusions,
identical across conditions. This is not HF's seven-category fee protocol.

Dispatch rechecks at actual paid departure using the latest issued forecast;
forecast churn invalidates certificates. No future truth is planner-visible.
Execution failure terminates immediately. UNKNOWN, NOT_VIABLE, wall/state cap,
forecast/dispatch error, deadline, energy and actuator failure are retained.
An internal exception persists public inputs/events before propagating; setup
failure records measured unapplied work if no execution state exists. No retry.
Post-service cleanup is never recast as planner latency. All paid-time key changes
remain part of closed-loop outcomes, limiting search-only causal interpretation.

## Sample precision, primaries and statistics

Statistical unit=seeded base, paired across conditions. Nominal and stress are
never pooled. No historical base, development episode or deterministic replay
enters the new denominator. Fixed maximum is4320 cells; no optional stopping.

Three primary binary delivery comparisons:
- stress full-v3 minus frozen-v2;
- nominal full-v3 minus v3-Air-disabled;
- nominal full-v3 minus frozen-Forward.

Success=original actual Ground stationary service by unchanged deadline.
Two-sided exact McNemar for each, common Holm family(3) FWER alpha .05. No other
primary test is added. State-cap/UNKNOWN reduction is computational description.
All other full-v3 contrasts in both strata, including BM-MCTS and three components,
are descriptive with pointwise95% CIs; no superiority/equivalence interpretation
from nonsignificant differences. No formal nominal noninferiority hypothesis.

Paired stratified bootstrap10,000 PCG64(93571) draws, reset per contrast; nominal
family×topology, stress additionally scale. Shared draw weights across success,
state_caps,unknown,caps,planning_s,energy_j,paid_s,expanded,transitions. Report
point differences, both/left/right/neither2×2 and pointwise percentile CIs.
These CIs are not multiplicity-adjusted simultaneous confidence intervals.
Marginal rates use Wilson95% intervals. Independent exact/SciPy/Holm/bootstrap
path verifies registered results. No post-result test replacement or deleted arm.

Matched-binary sensitivity is saved before exposure in power-sensitivity.json.
Conservative per-primary alpha=.05/3: n288 has about.805 power under discordance
(.10,.03), .514 under(.08,.03), .277 under(.08,.04). n192 has about.607 under
(.12,.04) and .366 under(.10,.04). This is budget-constrained sensitivity, not
80% power under every plausible effect. A small MCTS effect is underpowered;
its comparison remains descriptive. No assumption converts all old caps to success.

## Resource and mechanism reporting

All episodes, including failures, contribute to wall and fee descriptions.
Report per-call p50/p90/max; per-episode total/max; wall/state cap calls, first-call
cap, UNKNOWN/NOT_VIABLE and full endpoint counts; simulations, effective/generated/
stale labels, bound/prune events, queue peak; Air/Ground distance and transitions;
energy/exposure and peak RSS (fresh whole-process before archival, not planner-only).
V1/v2 Bellman solves, v3 effective pops, Forward label pops and MCTS simulations
are different work units. Raw counters never imply identical computation.
Full-versus-Air success discordances do not alone prove physical Air necessity.
Any planner-independent Ground reachability lower-bound diagnostic is separately
marked DIAGNOSTIC_ONLY and does not give success credit to unexecuted routes.

## Freeze, persistence, stopping and recommendation

Before formal invocation: all finite correctness/boundary tests, selected original
nonphysics regression,72-cell development input/fee/isolation audit, source review,
runner/analysis fixture tests, storage estimate and seed independence must pass.
Then exclusive freeze binds source/protocol/config/analysis and archives it.
Historical v3 and earlier evidence is bound separately and verified unchanged.
Each invocation has atomic STARTED/CLOSED ledger, exclusive cell directory and
source checks. Early abort consumes the cell; no replacement. Serious algorithm,
protocol or integrity bug stops the formal branch, retains all evidence and does
not mix repaired code into one candidate. Ordinary derived-script fixes may occur
only in a separately identified posthoc layer with raw/source preserved.

Archive public pickle and events losslessly after closed execution, with byte
roundtrip verification. No model work is moved outside decide. Disk safety floor
300MB stops before the next cell; projected storage is checked prefreeze.

Recommendation gate fixed before exposure: all3 primary Holm p<.05 with positive
delivery differences; stress v3 state caps lower than v2; nominal observed full-v3
minus v2 difference nonnegative; no unresolved correctness/integrity blocker.
Passing supports PAPER1_V3_ADOPTION_RECOMMENDED; otherwise PAPER1_V2_RETAINED
under this gate, with actual effects/uncertainties reported. Observed nominal
nonloss is not a noninferiority proof. MCTS need not lose. User retains the final
manuscript decision. Never rename old evidence or overwrite the current manuscript.

Final states: PHASE8C_COMPLETE / COMPLETE_WITH_LIMITATIONS / BLOCKED_WITH_EVIDENCE.
Codex1 two-code-path checks and Codex3 same-family independent-context review are
explicitly distinguished from external/human peer review. No new Gazebo, native,
HF-lite evaluation, SECF or Paper2 run is authorized by this protocol.

FROZEN BEFORE FIRST FORMAL INVOCATION: this complete design is fixed before the
first development episode; source/archive freeze after verified gates. Direct
cell entry requires a coordinator-issued single-use claim matching the latest
STARTED ledger entry, exact base/index/condition and active batch. Consumption is
exclusive before setup/planning, so a failed or duplicate invocation cannot bypass
the ledger. Freeze rechecks the complete development source snapshot and binds
preformal evidence hashes; stale development/log PASS cannot admit changed code.

Automatic material generation ends at PHASE8C_ANALYSIS_COMPLETE_REVIEW_PENDING,
with a statistical-gate label only. Final scientific recommendation additionally
requires actual Codex3 result-review artifacts, bound to freeze.json, explicitly
stating disposition/blockers and same-family/non-human scope. finalize_review.py
then derives the final state; pending review cannot be passed off as final adoption.

## Pre-formal development revision r2 (2026-10-23)

R1 was stopped after a source audit found eager v3/ablation imports outside the
PREPARATION interval. Its2 touched bases/15 attempted cells (14 closed,1 interrupted)
remain permanently under development/, with the original source archive. The
interrupted15th cell has manifest/events but no public pickle/summary; missing raw
is explicit and cannot be reconstructed or counted as completed evidence.

R2 restores lazy method imports inside measured factory preparation; it changes
no planner algorithm or parameter. A clean-process test prevents recurrence.
Coordinator interruption now forwards SIGINT and waits for child exception/raw
cleanup before exiting. A genuinely unresponsive/killed child remains an
infrastructure failure with potentially incomplete raw, never a normal completion.

New fixed R2 development:8 bases/72 cells under development-r2/, namespace141,000,000,
same method-independent balancing rule, one attempt per cell, no replacement of
R1 failures. Total independent development bases touched/planned=2+8=10<=12.
The six uninvoked R1 base plans consume no invocation but their namespace is retired.
Only R2's exact source snapshot and complete audit can admit the formal freeze.
The fresh150M/160M formal matrix and all statistical rules are unchanged/unexposed.
