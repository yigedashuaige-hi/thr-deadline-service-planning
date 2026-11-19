"""Serial descriptive performance; nonsemantic, constant-size observations."""
import argparse
from dataclasses import asdict
import gzip
import json
import os
import pickle
import sys
from .benchmark_runner import _run_episode, run_development
from .benchmark_registry import registry
from .logging import canonical, output_path
from .phase6_runner import STANDARD_IMAGE, _save, validate_summary
from .phase7_6_runner import host_configuration
from .phase7_7_sets import PROTOCOL_ID, ROOT, DRY_ROOT, BUDGET_METHODS, Cell, planner, scenario, validate_setup


class CaptureResources:
    """Delegate unchanged; existing counters and cache lengths only, no profiler."""
    def __init__(self, delegate):
        self.delegate = delegate
        self.configuration = delegate.configuration
        self.calls, self.resources = [], []

    def decide(self, observation, graph, segment_id):
        self.calls.append((observation, graph, segment_id))
        decision = None
        try:
            decision = self.delegate.decide(observation, graph, segment_id)
            return decision
        finally:
            row = dict(deadline_slack_s=observation.mission.deadline_s-observation.sim_time,
                       graph_vertices=len(graph.vertices), graph_arcs=len(graph.arcs))
            if self.configuration.name == "thr_v2":
                e = self.delegate._planner.evaluator
                row["unique_bellman_states_reported"] = (decision.diagnostics.expanded_states
                    if decision and decision.diagnostics else None)
                row["state_budget"] = self.configuration.state_limit
                if e is not None:
                    row.update(window_work=asdict(e.work), window_cache_entries=len(e.windows),
                        cell_mask_entries=len(e.cell_masks), point_cache_entries=len(e._cache),
                        shallow_cache_bytes=sum(sys.getsizeof(d) for d in
                            (e.windows,e.cell_masks,e.boundaries,e._cache)))
            self.resources.append(row)


def cell_path(root, cell, method):
    return root / cell.suite / cell.entry.family / cell.entry.instance_id.rsplit("/",1)[1] / method


def run_cell(cell, method, output, *, dry=False):
    if (not dry and (cell not in validate_setup() or method not in cell.methods)) or (dry and cell.entry not in registry()):
        raise ValueError("Only frozen cells or original development dry checks")
    p = CaptureResources(planner(method))
    if dry:
        run_development(cell.entry, p, output, method_id=method)
    else:
        _run_episode(cell.entry,p,output,method_id=method,purpose=f"phase7_7_{cell.suite}_descriptive",
                     episode_id="phase7.7-exploratory-episode",max_macros=64,generated=scenario(cell))
    r = json.loads((output / "summary.json").read_text())
    validate_summary(r)
    if len(p.calls) != r["planning_calls"] or len(p.resources) != r["planning_calls"]:
        raise ValueError("Missing public input or resource observations")
    _save(output / "resources.json", p.resources)
    with (output / "public_inputs.pkl.gz").open("xb") as file:
        with gzip.GzipFile(fileobj=file,mode="wb",mtime=0) as stream:
            pickle.dump(p.calls,stream,protocol=4)


def run_batch(dry=False):
    selected = validate_setup()
    if os.environ.get("HYBRID_STANDARD_IMAGE") != STANDARD_IMAGE:
        raise ValueError("Use standard Docker")
    if dry:
        e = next(e for e in registry() if e.family=="control" and e.instance_id.endswith("/0002"))
        selected = (Cell("budget",e,e.instance_id),)
    root = output_path(DRY_ROOT if dry else ROOT)
    root.mkdir(parents=True,exist_ok=False)
    expected = sum(len(c.methods) for c in selected)
    _save(root / "batch.json", dict(protocol=PROTOCOL_ID,purpose="development_only" if dry else "fresh_exploratory_descriptive",
        cells=[asdict(c) for c in selected],planned_runs=expected,repetitions=1,host=host_configuration(),
        configurations={m:asdict(planner(m).configuration) for c in selected for m in c.methods}))
    active, completed = None, 0
    try:
        for i,c in enumerate(selected):
            shift = i % len(c.methods)
            for method in c.methods[shift:]+c.methods[:shift]:
                active = dict(suite=c.suite,entry=c.entry.instance_id,method=method)
                run_cell(c,method,cell_path(root,c,method),dry=dry)
                completed += 1
                print(canonical(dict(completed=completed,total=expected,**active)),flush=True)
        _save(root / "status.json",dict(status="complete",completed_runs=completed,performance_runs=0 if dry else completed))
    except BaseException as exc:
        _save(root / "status.json",dict(status="invalid_incomplete",completed_runs=completed,affected=active,
            error=f"{type(exc).__name__}: {exc}",instruction="STOP; preserve evidence"))
        raise
    return root


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("validate","dry-check","evaluate"))
    a = p.parse_args()
    if a.mode=="validate":
        print(canonical(dict(cells=len(validate_setup()),runs=912,planner_invocations=0)))
    else:
        print(run_batch(a.mode=="dry-check"))


if __name__ == "__main__":
    main()
