"""Phase 6 frozen batch entrypoint; dry checks never execute held-out planners."""
import argparse
from dataclasses import asdict, fields
import json
import os
from pathlib import Path

from .benchmark_metrics import EpisodeMetrics, METRIC_VERSION, PRIMARY_METRIC, Termination
from .benchmark_registry import BENCHMARK_VERSION, Split, registry
from .benchmark_runner import _run_episode, run_development
from .logging import PROJECT_ROOT, canonical, output_path
from planners.baselines import CONFIGURATIONS, PLANNER_NAMES, make_planner


PROTOCOL_ID = "phase6-formal-v1"
FORMAL_ROOT = "results/phase6-formal-20261002"
DRY_ROOT = "results/phase6-dry-check-20261002"
STANDARD_IMAGE = "sha256:bfccb67d3ec25092f63e3cf743062a3319e11a42e21e34b6d2dbaaca44a57c22"


def validate_setup():
    """Pure registry/config validation: no generate, backend, or decide call."""
    protocol = PROJECT_ROOT / "docs/PHASE6_PROTOCOL.md"
    if f"**FROZEN — {PROTOCOL_ID}" not in protocol.read_text():
        raise ValueError("The final Phase 6 protocol must be frozen first")
    entries = registry(Split.FORMAL)
    if BENCHMARK_VERSION != "dynamic-hybrid-rescue-v2" or len(entries) != 32:
        raise ValueError("Frozen benchmark or formal pool changed")
    if PLANNER_NAMES != ("static", "forward", "hybrid_astar", "bm_mcts", "thr", "thr_ground"):
        raise ValueError("Frozen method set changed")
    if any(c.version != "paper1-baselines-v1" or c.wall_time_cap_s != 5 or c.macro_budget != 64
           for c in CONFIGURATIONS):
        raise ValueError("Frozen configuration/budgets changed")
    return entries


def validate_entry(entry, method):
    if entry not in validate_setup() or entry.split != Split.FORMAL:
        raise ValueError("Only exact default v2 formal registry entries are permitted; no OOD")
    if method not in PLANNER_NAMES:
        raise ValueError("Unknown frozen method")


def validate_summary(summary):
    required = {f.name for f in fields(EpisodeMetrics)}
    if not required <= summary.keys():
        raise ValueError("Incomplete frozen metric schema")
    if summary["schema_version"] != METRIC_VERSION or summary["primary_metric"] != PRIMARY_METRIC:
        raise ValueError("Frozen metric version changed")
    success = summary[PRIMARY_METRIC]
    if type(success) is not bool or summary["termination"] not in {t.value for t in Termination}:
        raise ValueError("Invalid success/termination value")
    if success != (summary["termination"] == Termination.DELIVERY_SUCCESS.value):
        raise ValueError("Success/termination inconsistency")
    delivered = summary["delivery_time_s"]
    if success:
        if delivered is None or delivered > summary["deadline_s"] + 1e-8 or summary["delivery_censored"]:
            raise ValueError("Invalid confirmed delivery")
    elif delivered is not None or summary["lateness_s"] is not None or not summary["delivery_censored"]:
        raise ValueError("Failure delivery time must stay null/censored")
    if len(summary["planning_latency_ms"]) != summary["planning_calls"]:
        raise ValueError("Planning latency/call mismatch")
    if len(summary["planning_work"]) != summary["planning_calls"]:
        raise ValueError("Planning work/call mismatch")
    # canonical rejects nonfinite values rather than permitting NaN in analysis.
    canonical(summary)


def run_formal(entry, method, output):
    validate_entry(entry, method)  # before planner construction/generation
    root = output_path(FORMAL_ROOT)
    if root not in output_path(output).parents:
        raise ValueError("Formal results must use the new Phase 6 formal root")
    planner = make_planner(method)
    expected = next(c for c in CONFIGURATIONS if c.name == method)
    if planner.configuration != expected:
        raise ValueError("Factory did not produce the frozen configuration")
    return _run_episode(entry, planner, output, max_macros=64, method_id=method,
                        purpose="phase6_formal", episode_id="phase6-formal-episode")


def _save(path, value):
    with path.open("x", encoding="utf-8") as stream:
        stream.write(canonical(value) + "\n")


def run_batch(*, dry_check=False):
    entries = validate_setup()
    if os.environ.get("HYBRID_STANDARD_IMAGE") != STANDARD_IMAGE:
        raise ValueError("Run Phase 6 inside the existing standard Docker")
    root = output_path(DRY_ROOT if dry_check else FORMAL_ROOT)
    root.mkdir(parents=True, exist_ok=False)  # fail before any planner if root exists
    if dry_check:
        entries = tuple(e for e in registry() if e.family == "control" and e.instance_id.endswith("/0002"))
    _save(root / "batch.json", dict(protocol=PROTOCOL_ID,
          purpose="phase6_development_dry_check" if dry_check else "phase6_formal",
          entries=[e.instance_id for e in entries], methods=PLANNER_NAMES,
          planned_runs=len(entries) * len(PLANNER_NAMES), repetitions=1))
    completed = 0
    active = None
    try:
        for index, entry in enumerate(entries):
            shift = index % len(PLANNER_NAMES)
            for method in PLANNER_NAMES[shift:] + PLANNER_NAMES[:shift]:
                active = dict(instance=entry.instance_id, method=method)
                output = root / entry.family / entry.instance_id.rsplit("/", 1)[1] / method
                if dry_check:
                    run_development(entry, make_planner(method), output, method_id=method)
                else:
                    run_formal(entry, method, output)
                summary = json.loads((output / "summary.json").read_text())
                validate_summary(summary)
                completed += 1
                print(canonical(dict(completed=completed, **active)), flush=True)
        _save(root / "status.json", dict(status="complete", completed_runs=completed,
                                        formal_runs=0 if dry_check else completed))
    except BaseException as error:
        _save(root / "status.json", dict(status="invalid_incomplete", completed_runs=completed,
              affected=active, error=f"{type(error).__name__}: {error}",
              instruction="STOP; preserve outputs; project owner decides confirmatory evidence"))
        raise
    return root


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("validate", "dry-check", "formal"))
    args = parser.parse_args(argv)
    if args.mode == "validate":
        entries = validate_setup()
        print(canonical(dict(protocol=PROTOCOL_ID, instances=len(entries), methods=PLANNER_NAMES,
                             planner_invocations=0)))
    else:
        print(run_batch(dry_check=args.mode == "dry-check"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
