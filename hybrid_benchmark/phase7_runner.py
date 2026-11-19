"""Unmodified primary planner delegates; diagnostic inputs saved outside latency."""
import argparse
import gzip
import json
import os
import pickle

from .benchmark_registry import registry
from .benchmark_runner import _run_episode, run_development
from .logging import canonical, output_path
from .phase6_runner import STANDARD_IMAGE, _save, validate_summary
from .phase7_sets import DRY_ROOT, PROTOCOL_ID, ROOT, validate_setup
from planners.baselines import PLANNER_NAMES, make_planner


class CapturePublicInputs:
    def __init__(self, planner):
        self.planner = planner
        self.configuration = planner.configuration
        self.calls = []

    def decide(self, observation, graph, segment_id):
        self.calls.append((observation, graph, segment_id))
        return self.planner.decide(observation, graph, segment_id)


def cell_path(root, suite, entry, method):
    suffix = f"{entry.topology}/scale{entry.scale}" if suite == "scale_sweep" else entry.instance_id.rsplit("/", 1)[1]
    return root / suite / entry.family / suffix / method


def run_cell(suite, entry, method, output, *, dry=False):
    if not dry and (suite, entry) not in validate_setup():
        raise ValueError("Only the predeclared OOD/sweep entries; no Phase 6 execution")
    if dry and entry not in registry():
        raise ValueError("Dry checks are development-only")
    p = make_planner(method)
    if method == "thr":
        p = CapturePublicInputs(p)
    if dry:
        run_development(entry, p, output, method_id=method)
    else:
        _run_episode(entry, p, output, purpose=f"phase7_{suite}_exploratory",
                     episode_id="phase7-primary-episode", method_id=method, max_macros=64)
    summary = json.loads((output / "summary.json").read_text())
    validate_summary(summary)
    if method == "thr":
        if len(p.calls) != summary["planning_calls"]:
            raise ValueError("Missing public profiling input")
        with (output / "public_profile_inputs.pkl.gz").open("xb") as file:
            with gzip.GzipFile(fileobj=file, mode="wb", mtime=0) as stream:
                pickle.dump(p.calls, stream, protocol=4)


def run_batch(*, dry=False):
    selected = validate_setup()
    if os.environ.get("HYBRID_STANDARD_IMAGE") != STANDARD_IMAGE:
        raise ValueError("Use existing standard Docker")
    root = output_path(DRY_ROOT if dry else ROOT)
    root.mkdir(parents=True, exist_ok=False)
    if dry:
        selected = tuple(("development", e) for e in registry() if e.family == "control" and e.instance_id.endswith("/0002"))
    _save(root / "batch.json", dict(protocol=PROTOCOL_ID, primary_runs=len(selected) * 6,
          purpose="development_only" if dry else "prespecified_exploratory_robustness_scaling",
          cells=[dict(suite=suite, instance_id=e.instance_id) for suite, e in selected],
          methods=PLANNER_NAMES, repetitions=1))
    completed, active = 0, None
    try:
        for i, (suite, entry) in enumerate(selected):
            shift = i % 6
            for method in PLANNER_NAMES[shift:] + PLANNER_NAMES[:shift]:
                active = dict(suite=suite, instance_id=entry.instance_id, method=method)
                run_cell(suite, entry, method, cell_path(root, suite, entry, method), dry=dry)
                completed += 1
                print(canonical(dict(completed=completed, **active)), flush=True)
        _save(root / "status.json", dict(status="complete", primary_runs=completed))
    except BaseException as exc:
        _save(root / "status.json", dict(status="invalid_incomplete", completed_runs=completed,
              affected=active, error=f"{type(exc).__name__}: {exc}", instruction="STOP; retain affected results"))
        raise
    return root


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("validate", "dry-check", "evaluate"))
    args = parser.parse_args(argv)
    if args.mode == "validate":
        selected = validate_setup()
        print(canonical(dict(protocol=PROTOCOL_ID, entries=len(selected), primary_runs=264, planner_invocations=0)))
    else:
        print(run_batch(dry=args.mode == "dry-check"))


if __name__ == "__main__":
    main()
