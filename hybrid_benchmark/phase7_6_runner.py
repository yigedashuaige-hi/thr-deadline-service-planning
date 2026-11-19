"""Serial fresh confirmation; unchanged common execution and planner delegates."""
import argparse
from dataclasses import asdict
import gzip
import json
import os
import pickle
import platform
from pathlib import Path

from .benchmark_registry import registry
from .benchmark_runner import _run_episode, run_development
from .logging import canonical, output_path
from .phase6_runner import STANDARD_IMAGE, _save, validate_summary
from .phase7_runner import CapturePublicInputs
from .phase7_6_sets import DRY_ROOT, METHODS, PROTOCOL_ID, ROOT, configuration, planner, validate_setup


def cell_path(root, suite, entry, method):
    return root / suite / entry.family / entry.instance_id.rsplit("/",1)[1] / method


def decisions(path):
    return [json.loads(line)["payload"] for line in (path / "events.jsonl").read_text().splitlines()
            if json.loads(line)["event_type"] == "planner_decision"]


def compare_runtime(parent):
    """Match recorded public values, never make extra planner/robot calls."""
    paths = [parent / m for m in ("thr", "thr_v2")]
    if not all((p / "public_inputs.pkl.gz").exists() for p in paths):
        return None
    calls = []
    for p in paths:
        with gzip.open(p / "public_inputs.pkl.gz", "rb") as stream:
            calls.append(pickle.load(stream))  # trusted local, public-only artifact
    ds = [decisions(p) for p in paths]
    matched, comparable, wall_interrupted = 0, 0, 0
    for i, (a, b) in enumerate(zip(*calls)):
        if a != b:
            continue  # trajectories may diverge after a compute interruption
        matched += 1
        if any(d[i]["reason"] == "planning_wall_time_cap" for d in ds):
            wall_interrupted += 1
        else:
            comparable += 1
            if ds[0][i] != ds[1][i]:
                raise ValueError("NON-INTERRUPTED FRESH SEMANTIC MISMATCH; stop and preserve evidence")
    return dict(matched_public_inputs=matched, comparable_decisions=comparable,
                equal_decisions=comparable, wall_interrupted=wall_interrupted)


def host_configuration():
    cpu = Path("/proc/cpuinfo").read_text()
    model = next(line.split(":",1)[1].strip() for line in cpu.splitlines() if line.startswith("model name"))
    cgroup = {}
    for name in ("cpu.max", "memory.max", "cpuset.cpus.effective"):
        path = Path("/sys/fs/cgroup") / name
        cgroup[name] = path.read_text().strip() if path.exists() else None
    return dict(platform=platform.platform(), python=platform.python_version(), cpu_model=model,
                logical_cpus=os.cpu_count(), affinity=sorted(os.sched_getaffinity(0)),
                memory_total=Path("/proc/meminfo").read_text().splitlines()[0], cgroup=cgroup,
                scheduler="default; serial jobs, no affinity changes", image=STANDARD_IMAGE)


def run_cell(suite, entry, method, output, *, dry=False):
    if (dry and entry not in registry()) or (not dry and (suite,entry) not in validate_setup()):
        raise ValueError("Only exact frozen fresh entries or development dry check")
    p = planner(method)
    if method in ("thr", "thr_v2"):
        p = CapturePublicInputs(p)  # one append, no profiling, identical delegate
    if dry:
        run_development(entry,p,output,method_id=method)
    else:
        _run_episode(entry,p,output,purpose=f"phase7_6_{suite}_confirmatory",
                     episode_id="phase7.6-primary-episode",method_id=method,max_macros=64)
    summary = json.loads((output / "summary.json").read_text())
    validate_summary(summary)
    if method in ("thr", "thr_v2"):
        if len(p.calls) != summary["planning_calls"]:
            raise ValueError("Missing recorded public input")
        with (output / "public_inputs.pkl.gz").open("xb") as file:
            with gzip.GzipFile(fileobj=file,mode="wb",mtime=0) as stream:
                pickle.dump(p.calls,stream,protocol=4)
    return compare_runtime(output.parent) if method in ("thr", "thr_v2") else None


def run_batch(*, dry=False):
    selected = validate_setup()
    if os.environ.get("HYBRID_STANDARD_IMAGE") != STANDARD_IMAGE:
        raise ValueError("Use existing standard Docker")
    if dry:
        selected = tuple(("development", e) for e in registry() if e.family == "control" and e.instance_id.endswith("/0002"))
    root = output_path(DRY_ROOT if dry else ROOT)
    root.mkdir(parents=True,exist_ok=False)
    _save(root / "batch.json",dict(protocol=PROTOCOL_ID,planned_runs=len(selected)*7,
          cells=[dict(suite=s,entry=asdict(e)) for s,e in selected],methods=METHODS,repetitions=1,
          configurations={m:asdict(configuration(m)) for m in METHODS},host=host_configuration(),
          purpose="development_only" if dry else "fresh_confirmatory"))
    completed, active = 0, None
    try:
        for index,(suite,entry) in enumerate(selected):
            shift = index % 7
            for method in METHODS[shift:] + METHODS[:shift]:
                active = dict(suite=suite,instance_id=entry.instance_id,method=method)
                matched = run_cell(suite,entry,method,cell_path(root,suite,entry,method),dry=dry)
                completed += 1
                print(canonical(dict(completed=completed,**active,runtime_equivalence=matched)),flush=True)
        _save(root / "status.json",dict(status="complete",primary_runs=0 if dry else completed,
                                        completed_runs=completed))
    except BaseException as exc:
        _save(root / "status.json",dict(status="invalid_incomplete",completed_runs=completed,
              affected=active,error=f"{type(exc).__name__}: {exc}",instruction="STOP; preserve affected evidence"))
        raise
    return root


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=("validate","dry-check","evaluate"))
    args = parser.parse_args(argv)
    if args.mode == "validate":
        print(canonical(dict(entries=len(validate_setup()),primary_runs=3360,planner_invocations=0)))
    else:
        print(run_batch(dry=args.mode=="dry-check"))


if __name__ == "__main__":
    main()
