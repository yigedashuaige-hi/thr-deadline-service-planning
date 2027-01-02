# Independent MCTS budget sensitivity — frozen 2027-01-02

Question: Does the successful-mission versus computation trade-off change when the existing task-adapted MCTS uses fewer or more rollouts? This study does not select a winning budget or alter the formal E1 comparison.

Use 48 cases chosen from configuration metadata alone, one per category (4) × topology (2) × deadline index (3) × intensity (2). Assign scale 1+(category+topology+deadline+intensity)%3 and replicate (category+2*topology+deadline+intensity)%4. Store all indices and input seeds in freeze.json before measurements. Do not inspect outcomes to select instances.

Conditions: MCTS 32/64/128/256/512 simulations, depth64, original search seed1729 and every other original rollout/reward parameter. Run unchanged THR and TD-A*-Windows on the same 48 inputs. All use the original charged-control FAST runtime, 5-second per-decision guard, 64-macro cap, original forecast/energy/transition/service semantics, and same CPU/environment. Replanning and computation advance the mission clock. Case/condition order rotates, each episode is a fresh process and only one episode runs at once. Freeze original source hashes; do not change algorithm files.

Use the original Ubuntu22.04/Python3.10.12 image (ubuntu2204:backup, b f c c b 6 7 d 3 e c 2 with spaces removed) pinned to CPU2; no GPU is needed. A separate development case may establish execution and runtime, but is excluded from formal statistics. The declared48-case matrix is not adjusted after outcomes.

Report success counts over48, episode median complete-decision latency aggregated by p90 across48, pooled decision p90 separately, and episode cumulative planning/control computation. For uncertain differences bootstrap paired base instances (10000 draws) and label subset findings exploratory. Report requested and actually completed rollouts, guard hits and all failure outcomes. Energy/deadline-margin comparisons use joint-success cases only and state the denominator. Preserve all outcomes and raw logs. Never pool with or replace original E0/E1. Any negative or null finding that affects the main latency claim is reported.

The existing independent exhaustive toy-graph oracles and boundary regressions will be checked before commissioning new oracle work. An interval-projection baseline is included only if it adds a genuinely distinct computation strategy under the same no-wait/task semantics; renaming equivalent projection does not count as a new baseline.
