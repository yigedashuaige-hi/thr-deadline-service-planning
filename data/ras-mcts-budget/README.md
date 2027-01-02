# Download and extract first

Download [RAS_MCTS_Budget_Data.zip](RAS_MCTS_Budget_Data.zip), extract it, and open `RAS_MCTS_Budget_Data/results/ras-mcts-budget-20270102/README.md`. The instructions below apply to that extracted study directory, where the complete formal logs are present. The adjacent analysis tables are convenient copies.

# Independent MCTS budget sensitivity (2027-01-02)

48 metadata-selected E1 inputs × seven conditions = 336 complete recorded episodes. This exploratory follow-up reuses E1 inputs; it does not add independent E1 instances or replace the original E0/E1 evidence. The original scientific artifact and tag remain v1.0. All five MCTS budgets and both deterministic comparators are retained.

Read PROTOCOL.md, freeze.json and complete.json. `formal/` contains every episode's summary, execution events, public inputs, realized hazard record and source binding. `validation/` contains one launch check excluded from all statistics. `ledger.jsonl` and run.log retain the complete measured schedule. The frozen runner is study.py; analyze.py and analyze_existing_e1.py are subsequent read-only analysis scripts, outside the frozen planner/runtime source set.

## Reconstruct recorded analyses (no planner runs)

From this study directory, with Python 3 and NumPy (tested 1.26.4):

```bash
python3 analyze.py
python3 analyze_existing_e1.py
```

`analysis/` reports all outcomes, both latency definitions, cumulative costs, actual completed simulations, guard hits, paired completion uncertainty and joint-success resource differences. The second command reads the original included `data/e1/episodes.csv` and reproduces descriptive jointly successful E1 resource comparisons. It runs no new E1 experiment. Completion: MCTS 32/64/128/256/512 gives 45/42/45/42/44 of 48; THR 43, TD-A*-Windows 45. Every paired completion interval against THR spans zero. Lower budgets narrow the latency gap; there is no monotonic completion gain. See the Technical Supplement, Section 11, for units and inference scope.

## Fresh measurement

The archive includes unchanged frozen Python source trees and their hashes in freeze.json. For a fresh study, extract into a separate directory, preserve this completed record, and create a new `results/ras-mcts-budget-20270102/` containing only study.py, freeze.json, PROTOCOL.md and the analysis scripts. Keep the directory layout: study.py locates the repository two levels above it. From the repository root run:

```bash
taskset -c 2 python3 results/ras-mcts-budget-20270102/study.py run
```

This refuses an existing ledger or episode directory and verifies frozen source and runner hashes. Do not run it over the retained observations or re-freeze the completed matrix. The measured environment was Ubuntu 22.04, Python 3.10.12, original local image ubuntu2204:backup (image prefix bfccb67d3ec2), serial fresh processes pinned to CPU 2; no GPU. The Python planning core is standard-library only. Measured computation advances mission time, so new hardware can change execution outcomes. Full image distribution is not included; the source, configuration, environment description and every measured observation are provided.

## Reuse

Original study code: MIT. Original generated data: CC BY 4.0; retain authors and cite the manuscript and original v1.0 archive https://doi.org/10.5281/zenodo.25796825 . This independent study is supplied separately from that immutable archive. See root LICENSE and DATA_LICENSE.md. The archive manifest binds all distributed payload files.
