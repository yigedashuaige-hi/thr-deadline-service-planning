"""Descriptive robustness/scaling analysis, independent of Phase 6 inference."""
import argparse
from collections import Counter
from dataclasses import asdict
import json
import random

from .benchmark_metrics import PRIMARY_METRIC
from .benchmark_registry import FAMILIES, OOD_DIMENSIONS, registry
from .logging import canonical, output_path
from .phase6_runner import FORMAL_ROOT, STANDARD_IMAGE, _save, validate_summary
from .phase6_statistics import COMPARATORS, DELIVERY, SECONDARY, describe, method_summary, quantile, wilson
from .phase7_runner import cell_path
from .phase7_sets import DRY_ROOT, ROOT, validate_setup
from planners.baselines import CONFIGURATIONS, PLANNER_NAMES

HAZARD_REASONS = {"collapsed_route", "collapsed_site", "fire_at_site", "ground_fire", "air_fire",
                  "air_smoke", "unsafe_takeoff_site", "unsafe_landing_site"}


def paired_ci(groups):
    groups = [list(g) for g in groups if g]
    n = sum(map(len, groups))
    if not n:
        return dict(n=0, mean=None, ci95=[None, None])
    mean = sum(map(sum, groups)) / n
    if all(len(set(g)) == 1 for g in groups):
        return dict(n=n, mean=mean, ci95=[mean, mean])
    rng = random.Random(7007)
    draws = [sum(sum(g[rng.randrange(len(g))] for _ in g) for g in groups) / n for _ in range(10000)]
    return dict(n=n, mean=mean, ci95=[quantile(draws, .025), quantile(draws, .975)])


def load_complete(*, dry=False):
    root = output_path(DRY_ROOT if dry else ROOT)
    selected = validate_setup()
    if dry:
        selected = tuple(("development", e) for e in registry() if e.family == "control" and e.instance_id.endswith("/0002"))
    status = json.loads((root / "status.json").read_text())
    batch = json.loads((root / "batch.json").read_text())
    if status != dict(status="complete", primary_runs=len(selected) * 6):
        raise ValueError("Incomplete/invalid batch: STOP analysis")
    if (batch["cells"] != [dict(suite=suite, instance_id=e.instance_id) for suite, e in selected]
            or batch["methods"] != list(PLANNER_NAMES) or batch["repetitions"] != 1):
        raise ValueError("Unexpected primary units")
    paths, rows = set(), []
    for suite, entry in selected:
        common, initial_forecast = None, None
        for method in PLANNER_NAMES:
            path = cell_path(root, suite, entry, method)
            paths.add(path / "summary.json")
            summary = json.loads((path / "summary.json").read_text())
            manifest = json.loads((path / "manifest.json").read_text())
            validate_summary(summary)
            expected_config = json.loads(canonical(next(c for c in CONFIGURATIONS if c.name == method)))
            if (manifest["registry_entry"] != json.loads(canonical(entry)) or
                    manifest["planner_configuration"] != expected_config or
                    manifest["docker_image_id"] != STANDARD_IMAGE or manifest["method_id"] != method or
                    manifest["purpose"] != ("benchmark_development_only" if dry else f"phase7_{suite}_exploratory")):
                raise ValueError("Frozen manifest mismatch")
            shared = {k: manifest[k] for k in ("registry_entry", "config", "route_graph", "backend", "metric_schema", "deadline_s")}
            if common is not None and shared != common:
                raise ValueError("Methods have different graph/backend/instance/metrics")
            common = shared
            events = [json.loads(line) for line in (path / "events.jsonl").read_text().splitlines()]
            forecast = next(e["payload"] for e in events if e["event_type"] == "forecast_issued")
            if initial_forecast is not None and forecast != initial_forecast:
                raise ValueError("Different issued initial forecast")
            initial_forecast = forecast
            decisions = [e["payload"] for e in events if e["event_type"] == "planner_decision"]
            runtime = [e["payload"] for e in events if e["event_type"] == "execution_result"]
            profiles = json.loads((path / "thr_profiles.json").read_text()) if method == "thr" and (path / "thr_profiles.json").exists() else []
            rows.append(dict(instance_id=entry.instance_id, family=entry.family, topology=entry.topology,
                scale=entry.scale, axis=entry.ood_dimension, suite=suite, method=method,
                base_id=entry.instance_id.rsplit("/", 1)[0], graph_vertices=len(manifest["route_graph"]["vertices"]),
                graph_arcs=len(manifest["route_graph"]["arcs"]), profiles=profiles,
                viable_execution_failures=sum(r["failure_reason"] is not None and d["status"] == "ACTION"
                                             for d, r in zip((d for d in decisions if d["status"] == "ACTION"), runtime)), **summary))
    if set(root.rglob("summary.json")) != paths:
        raise ValueError("Unexpected/duplicate/missing primary cell")
    return rows


def rates(rows):
    result = method_summary(rows)
    def cap_count(row):
        if row["method"] == "bm_mcts":
            return sum(w is not None and w["budget_exhausted"] and w["simulations"] < 256 for w in row["planning_work"])
        return int(row["termination_reason"] == "planning_wall_time_cap")
    for name, numerator in (
            ("unknown", sum(r["termination"] == "UNKNOWN" for r in rows)),
            ("episode_cap", sum(cap_count(r) > 0 for r in rows)),
            ("dynamic_hazard_failure", sum(r["termination"] == "EXECUTION_FAILURE" and r["termination_reason"] in HAZARD_REASONS for r in rows))):
        result[name] = dict(count=numerator, n=len(rows), estimate=numerator / len(rows), ci95=wilson(numerator, len(rows)))
    work = [w for r in rows for w in r["planning_work"] if w is not None]
    # MCTS can keep an incumbent on its internal wall interruption; budgets otherwise fixed.
    cap_calls = sum(cap_count(r) for r in rows)
    result.update(cap_calls=cap_calls, planning_calls=sum(r["planning_calls"] for r in rows),
                  graph_vertices=describe(r["graph_vertices"] for r in rows), graph_arcs=describe(r["graph_arcs"] for r in rows))
    return result


def paired_contrast(rows, left="thr", right="forward", *, pair_field="instance_id", left_rows=None, right_rows=None):
    left_rows = [r for r in rows if r["method"] == left] if left_rows is None else left_rows
    right_rows = [r for r in rows if r["method"] == right] if right_rows is None else right_rows
    cells = {r[pair_field]: r for r in right_rows}
    pairs = [(r, cells[r[pair_field]]) for r in left_rows]
    counts = Counter((a[PRIMARY_METRIC], b[PRIMARY_METRIC]) for a, b in pairs)
    def groups(field, joint=False):
        return [[a[field] - b[field] for a, b in pairs if a["family"] == family and
                 (not joint or a[PRIMARY_METRIC] and b[PRIMARY_METRIC])] for family in FAMILIES]
    return dict(n=len(pairs), both_success=counts[True, True], left_only=counts[True, False],
                right_only=counts[False, True], neither=counts[False, False],
                success_difference=paired_ci(groups(PRIMARY_METRIC)),
                secondary={f: paired_ci(groups(f)) for f in SECONDARY},
                joint_success_n=counts[True, True],
                delivery_joint_success={f: paired_ci(groups(f, True)) for f in DELIVERY})


def section(rows):
    return dict(methods={m: rates([r for r in rows if r["method"] == m]) for m in PLANNER_NAMES},
                thr_comparisons={m: paired_contrast(rows, right=m) for m in COMPARATORS},
                forward_minus_static=paired_contrast(rows, "forward", "static"))


def profiling_summary(rows):
    profiles = [p for r in rows if r["method"] == "thr" for p in r["profiles"]]
    count_keys = sorted({k for p in profiles for k in p["counts"]})
    time_keys = sorted({k for p in profiles for k in p["inclusive_times_ms"]})
    return dict(calls=len(profiles), interrupted=sum(p["partial"] for p in profiles),
                decisions_equal=sum(p["decision_equal"] for p in profiles),
                wall_boundary_mismatches=sum(not p["decision_equal"] and p["wall_boundary_sensitive"] for p in profiles),
                timeout_phases=dict(Counter(p["timeout_phase"] for p in profiles if p["partial"])),
                counters={k: describe(p["counts"].get(k, 0) for p in profiles) for k in count_keys},
                inclusive_times_ms={k: describe(p["inclusive_times_ms"].get(k, 0) for p in profiles) for k in time_keys},
                observer_affected=True, partial_counts_are_lower_bounds=True)


def analyze(rows):
    ood = [r for r in rows if r["suite"] == "ood"]
    sweep = [r for r in rows if r["suite"] == "scale_sweep"]
    nominal = json.loads((output_path(FORMAL_ROOT) / "analysis.json").read_text())["overall"]
    axes = {axis: section([r for r in ood if r["axis"] == axis]) for axis in OOD_DIMENSIONS}
    for axis, value in axes.items():
        value["unpaired_change_from_phase6_nominal"] = {m: dict(
            success_pp=100 * (v["success_estimate"] - nominal[m]["success_estimate"]),
            latency_total_mean_ms=v["secondary"]["planning_latency_total_ms"]["mean"] - nominal[m]["secondary"]["planning_latency_total_ms"]["mean"],
            unknown_pp=100 * (v["unknown"]["estimate"] - nominal[m]["terminations"]["UNKNOWN"] / 32),
            episode_cap_pp=100 * (v["episode_cap"]["estimate"] - nominal[m]["wall_cap_unknowns"] / 32))
            for m, v in value["methods"].items()}
    diagnostics = []
    for r in rows:
        if r["method"] != "thr":
            continue
        others = [v for v in rows if v["instance_id"] == r["instance_id"] and v["method"] != "thr" and v[PRIMARY_METRIC]]
        if r["termination"] == "NOT_VIABLE" and others or r["termination"] == "EXECUTION_FAILURE":
            diagnostics.append(dict(instance_id=r["instance_id"], suite=r["suite"], reason=r["termination_reason"],
                classification="possible_Paper2_diagnostic_not_activation_evidence",
                successful_comparators=[v["method"] for v in others]))
    return dict(label="prespecified_descriptive_exploratory", primary_runs=len(rows),
                ood_overall=section(ood), ood_axes=axes,
                ood_families={f: section([r for r in ood if r["family"] == f]) for f in FAMILIES},
                ood_axis_families={axis: {f: section([r for r in ood if r["axis"] == axis and r["family"] == f])
                                         for f in FAMILIES} for axis in OOD_DIMENSIONS},
                scale_levels={str(s): section([r for r in sweep if r["scale"] == s]) for s in (1, 2, 3)},
                scale_family_topology={str(s): {f: {t: section([r for r in sweep if r["scale"] == s and r["family"] == f and r["topology"] == t])
                    for t in ("parallel", "ladder")} for f in FAMILIES} for s in (1, 2, 3)},
                matched_scale_changes={str(s): {m: paired_contrast(sweep, m, m, pair_field="base_id",
                    left_rows=[r for r in sweep if r["method"] == m and r["scale"] == s],
                    right_rows=[r for r in sweep if r["method"] == m and r["scale"] == 1])
                    for m in PLANNER_NAMES} for s in (2, 3)},
                profiling=profiling_summary(rows), profiling_by_scale={str(s): profiling_summary([r for r in sweep if r["scale"] == s]) for s in (1, 2, 3)},
                profiling_by_axis={axis: profiling_summary([r for r in ood if r["axis"] == axis]) for axis in OOD_DIMENSIONS},
                paper2_diagnostics=diagnostics,
                limitations=["No new confirmatory tests or Phase 6 pooling", "n=4 per OOD axis; singleton strata yield degenerate paired CIs",
                             "Independent OOD versus nominal pools with topology/window confounding", "Observer-affected profiling times; partial counts are lower bounds"])


def markdown(result):
    lines = ["# Phase 7 robustness / scaling", "", "Prespecified descriptive/exploratory; 120 original OOD + 144 independent scale-sweep runs.", "",
             "| Set / scale | " + " | ".join(PLANNER_NAMES) + " |", "|---|" + "---:|" * 6]
    sections = [("OOD overall", result["ood_overall"])] + list(result["ood_axes"].items()) + [(f"Sweep scale{s}", v) for s, v in result["scale_levels"].items()]
    for label, value in sections:
        lines.append("| " + label + " | " + " | ".join(f"{value['methods'][m]['successes']}/{value['methods'][m]['n']}" for m in PLANNER_NAMES) + " |")
    lines += ["", "| THR OOD comparator | Δ pp [pointwise paired CI] | THR-only / other-only |", "|---|---:|---:|"]
    for m, value in result["ood_overall"]["thr_comparisons"].items():
        d = value["success_difference"]
        lines.append(f"| {m} | {100*d['mean']:.2f} [{100*d['ci95'][0]:.2f}, {100*d['ci95'][1]:.2f}] | {value['left_only']} / {value['right_only']} |")
    lines += ["", "| Method | OOD success Wilson CI | UNKNOWN | episode caps | hazard failures | total latency mean ms |", "|---|---:|---:|---:|---:|---:|"]
    for m, value in result["ood_overall"]["methods"].items():
        lo, hi = value["success_ci95"]
        lines.append(f"| {m} | {100*lo:.1f}–{100*hi:.1f}% | {value['unknown']['count']}/20 | {value['episode_cap']['count']}/20 | {value['dynamic_hazard_failure']['count']}/20 | {value['secondary']['planning_latency_total_ms']['mean']:.1f} |")
    lines += ["", "| Sweep scale | Graph vertices / arcs range | THR success | UNKNOWN / caps | THR mean total ms |", "|---|---:|---:|---:|---:|"]
    for s, value in result["scale_levels"].items():
        t = value["methods"]["thr"]
        v, a = t["graph_vertices"], t["graph_arcs"]
        lines.append(f"| {s} | {v['min']}–{v['max']} / {a['min']}–{a['max']} | {t['successes']}/8 | {t['unknown']['count']} / {t['episode_cap']['count']} | {t['secondary']['planning_latency_total_ms']['mean']:.1f} |")
    lines += ["", "All axis/family Wilson intervals, paired secondary CIs, terminations, nominal differences and profiles are in `analysis.json`.",
              "No Phase 6 pooling, additional replicates, equivalence claim or significance tests."]
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("dry-check", "evaluate"))
    args = parser.parse_args(argv)
    dry = args.mode == "dry-check"
    rows = load_complete(dry=dry)
    if dry:
        print(canonical(dict(development_runs=len(rows), new_ood_or_sweep_planner_runs=0, schema_shared_inputs="passed")))
    else:
        root = output_path(ROOT)
        if json.loads((root / "profiling-status.json").read_text())["status"] != "complete":
            raise ValueError("Related profiling diagnosis invalid/incomplete: STOP final analysis")
        result = analyze(rows)
        _save(root / "analysis.json", result)
        with (root / "analysis.md").open("x") as stream:
            stream.write(markdown(result))
        print(markdown(result))


if __name__ == "__main__":
    main()
