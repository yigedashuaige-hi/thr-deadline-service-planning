"""Read-only reuse of frozen evidence, not a performance experiment.

Run in the existing standard Docker. Old analysis entrypoints are deliberately
NOT invoked: only their loaders/pure analysis functions are reused, with all
planner decisions, episode execution and subprocess launches prohibited.
"""
import argparse
from collections import Counter
from contextlib import ExitStack, contextmanager
from dataclasses import asdict
import csv
import json
import math
import os
from pathlib import Path
import time
from unittest.mock import patch

PROTOCOL = "paper1-fast-only-8b-v1"
OUTPUT = Path("results/phase8b-fast-only-20261020-v1")
P76 = Path("results/phase7_6-confirmatory-20261003")
P77 = Path("results/phase7_7-mechanism-20261003")
LEDGER = Path("results/phase8a-comprehensive-20261020-v1/physics-budget.json")


def read(path):
    return json.loads(path.read_text())


def save(path, value):
    with path.open("x") as f:
        json.dump(value, f, indent=2, sort_keys=True, allow_nan=False)
        f.write("\n")


def equal(actual, expected, where="analysis"):
    """Compare every key/value; tolerate only floating summation roundoff."""
    if isinstance(expected, dict):
        if not isinstance(actual, dict) or actual.keys() != expected.keys():
            raise ValueError(f"{where}: mismatched fields")
        return sum(equal(actual[k], v, f"{where}/{k}") for k, v in expected.items())
    if isinstance(expected, (list, tuple)):
        if not isinstance(actual, (list, tuple)) or len(actual) != len(expected):
            raise ValueError(f"{where}: mismatched array")
        return sum(equal(a, b, f"{where}/{i}") for i, (a, b) in enumerate(zip(actual, expected)))
    if type(expected) is float:
        ok = isinstance(actual, (int, float)) and math.isfinite(actual) and math.isclose(
            actual, expected, rel_tol=1e-12, abs_tol=1e-12)
    else:
        ok = type(actual) is type(expected) and actual == expected
    if not ok:
        raise ValueError(f"{where}: {actual!r} != frozen {expected!r}")
    return 1


@contextmanager
def analysis_only():
    """Fail closed if an imported helper ever starts a run or native process."""
    from .benchmark_runner import ExistingHybridAdapter
    from planners.state_augmented_astar import StateAugmentedHybridAStar
    from planners.bm_mcts import BimodalMCTS
    from planners.thr import HybridPlanner
    with ExitStack() as stack:
        for target in ("subprocess.Popen", "os.system",
                       "hybrid_benchmark._runtime.backend.FastBackend.__init__",
                       "hybrid_benchmark.benchmark_runner._run_episode",
                       "hybrid_benchmark.phase7_6_runner._run_episode",
                       "hybrid_benchmark.phase7_7_runner._run_episode"):
            stack.enter_context(patch(target, side_effect=RuntimeError("evidence processing forbids execution")))
        for cls, name in ((ExistingHybridAdapter, "decide"),
                          (StateAugmentedHybridAStar, "decide"), (BimodalMCTS, "decide"),
                          (HybridPlanner, "plan")):
            stack.enter_context(patch.object(cls, name, side_effect=RuntimeError("no planner invocations")))
        yield


def check_record(path, generated):
    """Reconcile a raw cell with public generator inputs and recorded events."""
    from .logging import canonical
    m, r = read(path/"manifest.json"), read(path/"summary.json")
    for key, expected in (("config", asdict(generated.scenario)),
                          ("route_graph", asdict(generated.graph)),
                          ("seeds", asdict(generated.entry.seeds))):
        equal(m[key], json.loads(canonical(expected)), f"{path}/{key}")
    if m["deadline_s"] != r["deadline_s"]:
        raise ValueError("summary and manifest deadline mismatch")
    events = [json.loads(line) for line in (path/"events.jsonl").read_text().splitlines()]
    if [e["sequence"] for e in events] != list(range(len(events))):
        raise ValueError("duplicate, missing or reordered raw events")
    if {e["episode_id"] for e in events} != {r["episode_id"]}:
        raise ValueError("mixed raw episodes")
    decisions = [e for e in events if e["event_type"]=="planner_decision"]
    executions = [e for e in events if e["event_type"]=="execution_result"]
    if len(decisions)!=r["planning_calls"] or len(executions)!=r["macro_count"]:
        raise ValueError("raw decision/execution count mismatch")
    return len(events)


def verify_records(root=OUTPUT):
    """Additional exact generator/event reconciliation; no old files written."""
    from .phase6_runner import STANDARD_IMAGE
    if os.environ.get("HYBRID_STANDARD_IMAGE") != STANDARD_IMAGE:
        raise ValueError("standard Docker required")
    if root.resolve()!=OUTPUT.resolve() or read(root/"verification.json")["status"]!="REPRODUCED":
        raise ValueError("complete frozen-statistics reproduction first")
    from .benchmark_generator import generate
    from .phase7_6_sets import items, METHODS
    from .phase7_6_runner import cell_path as path76
    from .phase7_7_sets import cells, scenario
    from .phase7_7_runner import cell_path as path77
    counts=Counter()
    with analysis_only():
        for s,e in items():
            g=generate(e)
            for m in METHODS:
                counts["events"]+=check_record(path76(P76,s,e,m),g)
                counts["confirmatory_cells"]+=1
        for c in cells():
            g=scenario(c)
            for m in c.methods:
                counts["events"]+=check_record(path77(P77,c,m),g)
                counts["exploratory_cells"]+=1
    save(root/"raw_record_checks.json",dict(status="MATCH",**counts,new_runs=0,
        note="generator/config/graph/seeds/deadline and raw event sequence/call counts"))
    print(json.dumps(counts))


def validate_rows(rows, expected_keys):
    """No replacement/duplicate trials, failure deletion or invalid censoring."""
    from .phase6_runner import validate_summary
    keys = [(r["instance_id"], r["method"]) for r in rows]
    if len(keys) != len(set(keys)) or set(keys) != set(expected_keys):
        raise ValueError("missing, duplicate or extra evidence cells")
    for r in rows:
        validate_summary(r)
        lat = r["planning_latency_ms"]
        if not lat or any(not math.isfinite(t) or t < 0 for t in lat):
            raise ValueError("invalid latency")
        if not math.isclose(sum(lat), r["planning_latency_total_ms"], abs_tol=1e-8):
            raise ValueError("latency sum mismatch")
        if max(lat) != r["planning_latency_max_ms"]:
            raise ValueError("latency maximum mismatch")


def csv_file(path, rows):
    rows = list(rows)
    if not rows:
        raise ValueError("empty publication table")
    fields = list(dict.fromkeys(k for row in rows for k in row))
    with path.open("x", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows({k: json.dumps(v, sort_keys=True) if isinstance(v, (dict, list, tuple)) else v
                    for k, v in r.items()} for r in rows)


def publication_tables(p, q):
    """Copy ALL methods/strata/terminations and original paired results."""
    tables = {k: [] for k in ("success", "compute", "termination", "paired", "secondary",
                              "subgroups", "ablation", "mechanism", "mechanism_paired", "regime")}
    for s, methods in p["overall"].items():
        for m, r in methods.items():
            base = dict(stratum=s, method=m, n=r["n"])
            tables["success"].append(dict(base, successes=r["successes"], rate=r["success_estimate"],
                ci95_low=r["success_ci95"][0], ci95_high=r["success_ci95"][1]))
            lat = r["planning_latency_per_call_ms"]
            compute = dict(base, calls=lat["n"], call_p50_ms=lat["median"], call_p90_ms=lat["p90"],
                call_max_ms=lat["max"], cap_calls=r["cap_calls"], cap_episodes=r["episode_cap"]["count"],
                first_caps=r["first_plan_cap"]["count"], unknown=r["unknown"]["count"],
                termination_reasons=r["reasons"], null_counters=r["null_expanded_counters"],
                mcts_complete_256_calls=r["mcts_completed_256_calls"], search_work=r["search_work"])
            for field in ("planning_latency_total_ms", "planning_latency_max_ms"):
                for k in ("mean", "median", "p90", "max"):
                    compute[f"episode_{field}_{k}"] = r["secondary"][field][k]
            tables["compute"].append(compute)
            for term, n in r["terminations"].items():
                tables["termination"].append(dict(base, termination=term, count=n))
            for field, d in r["secondary"].items():
                tables["secondary"].append(dict(base, metric=field, population="all_runs", **d))
            for field, d in r["delivery_success_conditioned"].items():
                tables["secondary"].append(dict(stratum=s, method=m, metric=field,
                    population="success_conditioned_failures_censored", **d))
        for m, r in p["comparisons"][s].items():
            d = r["success_difference"]
            tables["paired"].append(dict(stratum=s, left=r["left"], right=m, n=r["n"],
                both=r["both_success"], left_only=r["left_only_success"], right_only=r["right_only_success"],
                neither=r["neither_success"], difference=d["mean"], ci95_low=d["ci95"][0],
                ci95_high=d["ci95"][1], inferential=r["inferential"], p_exact=r["p_exact"], p_holm=r["p_holm"],
                joint_success_delivery=r["joint_success_delivery"], secondary_paired=r["secondary"]))
        r = p["static_to_forward"][s]
        tables["ablation"].append(dict(stratum=s, mechanism="arrival_time: Forward-Static",
            n=r["n"], left_only=r["left_only_success"], right_only=r["right_only_success"],
            difference=r["success_difference"], inference="descriptive; no new test"))
        for m, name in (("forward", "deadline: THR-v2-Forward"), ("thr_ground", "cross_modal: full-Ground"),
                        ("thr", "implementation: v2-v1")):
            r = p["comparisons"][s][m]
            tables["ablation"].append(dict(stratum=s, mechanism=name, n=r["n"],
                left_only=r["left_only_success"], right_only=r["right_only_success"],
                difference=r["success_difference"], inference="original nominal Holm" if s=="nominal" else "descriptive"))
        for axis, groups in p["breakdown"][s].items():
            for value, methods2 in groups.items():
                for m, r in methods2.items():
                    tables["subgroups"].append(dict(stratum=s, axis=axis, value=value, method=m,
                        n=r["n"], successes=r["successes"], ci95=r["success_ci95"],
                        cap_episodes=r["episode_cap"]["count"], unknown=r["unknown"]["count"]))
    for suite in ("budget", "regime"):
        for m, r in q[suite].items():
            tables["mechanism"].append(dict(suite=suite, method=m, n_conditions=r["n"],
                independent_bases=r["independent_bases"], successes=r["successes"], ci95=r["success_ci95"],
                ci_method=r["ci_method"], latency=r["planning_latency_per_call_ms"],
                episode_total=r["secondary"]["planning_latency_total_ms"], semantic_categories=r["semantic_categories"],
                classification="exploratory_descriptive_only"))
        for r in q[suite+"_comparisons"]:
            tables["mechanism_paired"].append(dict(suite=suite, **r))
    for cell, r in q["regime_cells"].items():
        for m, d in r["methods"].items():
            tables["regime"].append(dict(cell=cell, method=m, n_conditions=d["n"], successes=d["successes"],
                independent_bases=d["independent_bases"], ci95=d["success_ci95"], classification="exploratory"))
    return tables


def consolidate(output):
    from .phase6_runner import STANDARD_IMAGE
    if os.environ.get("HYBRID_STANDARD_IMAGE") != STANDARD_IMAGE:
        raise ValueError("use scripts/dev_container.sh; no host analysis")
    if f"**FROZEN — {PROTOCOL}" not in Path("docs/PHASE8B_PROTOCOL.md").read_text():
        raise ValueError("freeze scope-reuse protocol first")
    if output.resolve() != OUTPUT.resolve():
        raise ValueError("only the frozen independent output root is allowed")
    output.mkdir(parents=True, exist_ok=False)
    started = time.perf_counter()
    preserved = {p: p.read_bytes() for p in (P76/"analysis.json", P77/"analysis.json", LEDGER)}
    progress = dict(protocol=PROTOCOL, status="RUNNING", new_planner_calls=0, new_physics_worlds=0,
                    independent_codex3_audit="PENDING", scope="read_only_existing_fast_evidence")
    try:
        with analysis_only():
            from . import phase7_6_statistics as s76, phase7_7_statistics as s77
            from .phase7_6_sets import items, METHODS
            from .phase7_7_sets import cells
            print("Loading all 3360 confirmatory cells and 912 exploratory cells", flush=True)
            rows, regression = s76.load_complete()
            exploratory = s77.load_complete()
            validate_rows(rows, ((e.instance_id, m) for _, e in items() for m in METHODS))
            validate_rows(exploratory, ((c.entry.instance_id, m) for c in cells() for m in c.methods))
            seeds76 = {v for _, e in items() for v in asdict(e.seeds).values()}
            seeds77 = {v for c in cells() for v in asdict(c.entry.seeds).values()}
            if seeds76 & seeds77:
                raise ValueError("confirmatory/exploratory seed overlap")
            if Counter(r["suite"] for r in rows) != dict(nominal=2688, stress=672):
                raise ValueError("stratum denominator mismatch")
            if Counter(r["suite"] for r in exploratory) != dict(budget=192, regime=720):
                raise ValueError("exploratory denominator mismatch")
            if (len({r["base_id"] for r in exploratory if r["suite"]=="budget"}),
                len({r["base_id"] for r in exploratory if r["suite"]=="regime"})) != (32,16):
                raise ValueError("do not count dependent regime conditions as fresh bases")
            print("Recomputing original 7.6 statistics (including all secondary CIs)", flush=True)
            p = s76.analyze(rows, regression)
            n76 = equal(p, read(P76/"analysis.json"), "phase7.6")
            print("Recomputing original 7.7 descriptive/cluster statistics", flush=True)
            q = s77.analyze(exploratory)
            n77 = equal(q, read(P77/"analysis.json"), "phase7.7")
            for name, data in publication_tables(p, q).items():
                csv_file(output / f"table_{name}.csv", data)
            # Old data, new analysis outputs; never label these as fresh runs.
            save(output/"verified_phase7_6_analysis.json", p)
            save(output/"verified_phase7_7_analysis.json", q)
            csv_file(output/"confirmatory_cells.csv", (dict(r,
                original_summary=str(P76 / r["suite"] / r["family"] / r["instance_id"].rsplit("/",1)[1] / r["method"] / "summary.json")) for r in rows))
            csv_file(output/"exploratory_cells.csv", exploratory)
            batch = read(P76/"batch.json")
            save(output/"frozen_configuration.json", dict(methods=batch["configurations"], host=batch["host"],
                note="copied historical configuration; no new latency measurements"))
            csv_file(output/"entries.csv", (dict(stratum=s, **asdict(e)) for s,e in items()))
            for path, original in preserved.items():
                if path.read_bytes() != original:
                    raise ValueError(f"read-only source changed: {path}")
            progress.update(status="REPRODUCED", primary_runs=len(rows), nominal_unique_entries=384,
                stress_unique_entries=96, exploratory_runs=len(exploratory), exploratory_independent_bases=48,
                scalar_values_checked=dict(phase7_6=n76, phase7_7=n77), runtime_regression=regression,
                saved_analyses_and_physics_ledger_unchanged=True, all_failures_retained=True,
                statistics="original functions/seeds/CIs/Holm; no newly selected tests",
                elapsed_analysis_wall_s=time.perf_counter()-started)
            save(output/"verification.json", progress)
            print(json.dumps(progress), flush=True)
    except BaseException as exc:
        save(output/"BLOCKED.json", dict(progress, status="BLOCKED", error=f"{type(exc).__name__}: {exc}"))
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    consolidate(parser.parse_args().output)
