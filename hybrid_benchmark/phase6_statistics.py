"""Predeclared Phase 6 matched analysis; no planner invocations or tuning."""
import argparse
from collections import Counter
from dataclasses import asdict
import json
import math
from pathlib import Path
import random
import statistics

from .benchmark_metrics import PRIMARY_METRIC, Termination
from .benchmark_registry import FAMILIES, Split, registry
from .logging import canonical, output_path
from .phase6_runner import DRY_ROOT, FORMAL_ROOT, PROTOCOL_ID, STANDARD_IMAGE, validate_summary
from planners.baselines import CONFIGURATIONS, PLANNER_NAMES


COMPARATORS = ("forward", "hybrid_astar", "bm_mcts", "static", "thr_ground")
SECONDARY = ("energy_used_j", "hazard_exposure_s", "ground_distance_m", "air_distance_m",
             "transition_distance_m", "completed_mode_transitions", "transition_attempts",
             "rejected_or_failed_transitions", "execution_failure_count", "macro_count",
             "planning_calls", "planning_latency_total_ms", "planning_latency_max_ms")
DELIVERY = ("delivery_time_s", "lateness_s")
BOOTSTRAPS = 10000


def quantile(values, p):
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * p
    lo, hi = math.floor(position), math.ceil(position)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (position - lo)


def describe(values):
    values = list(values)
    return dict(n=len(values), mean=statistics.mean(values) if values else None,
                sd=statistics.stdev(values) if len(values) > 1 else None,
                median=quantile(values, .5), q25=quantile(values, .25), q75=quantile(values, .75),
                min=min(values) if values else None, max=max(values) if values else None)


def wilson(successes, n):
    if n == 0:
        return [None, None]
    z = 1.959963984540054
    p = successes / n
    denominator = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denominator
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denominator
    return [max(0.0, center - half), min(1.0, center + half)]


def mcnemar_exact(thr_only, comparator_only):
    n = thr_only + comparator_only
    if not n:
        return 1.0
    return min(1.0, 2 * sum(math.comb(n, k) for k in range(min(thr_only, comparator_only) + 1)) / 2 ** n)


def holm(p_values):
    adjusted, previous = {}, 0.0
    for rank, name in enumerate(sorted(p_values, key=p_values.get)):
        previous = max(previous, min(1.0, (len(p_values) - rank) * p_values[name]))
        adjusted[name] = previous
    return adjusted


def paired_ci(groups):
    """Resample matched differences within families, retaining group counts."""
    groups = [list(g) for g in groups if g]
    n = sum(map(len, groups))
    if not n:
        return dict(n=0, mean=None, ci95=[None, None])
    rng = random.Random(6006)
    draws = []
    for _ in range(BOOTSTRAPS):
        total = sum(sum(g[rng.randrange(len(g))] for _ in g) for g in groups)
        draws.append(total / n)
    return dict(n=n, mean=sum(map(sum, groups)) / n,
                ci95=[quantile(draws, .025), quantile(draws, .975)])


def load_complete(root, *, dry_check=False):
    root = output_path(root)
    batch = json.loads((root / "batch.json").read_text())
    status = json.loads((root / "status.json").read_text())
    entries = registry(Split.FORMAL)
    if dry_check:
        entries = tuple(e for e in registry() if e.family == "control" and e.instance_id.endswith("/0002"))
    expected_runs = len(entries) * 6
    if (batch["protocol"] != PROTOCOL_ID or batch["entries"] != [e.instance_id for e in entries]
            or batch["methods"] != list(PLANNER_NAMES) or batch["repetitions"] != 1
            or batch["planned_runs"] != expected_runs or status["status"] != "complete"
            or status["completed_runs"] != expected_runs):
        raise ValueError("Incomplete/invalid/mismatched batch; no formal analysis")
    expected_paths, rows = set(), []
    for entry in entries:
        common = None
        first_forecast = None
        for method in PLANNER_NAMES:
            path = root / entry.family / entry.instance_id.rsplit("/", 1)[1] / method
            expected_paths.add(path / "summary.json")
            summary = json.loads((path / "summary.json").read_text())
            manifest = json.loads((path / "manifest.json").read_text())
            validate_summary(summary)
            expected_config = json.loads(canonical(asdict(next(c for c in CONFIGURATIONS if c.name == method))))
            expected_entry = json.loads(canonical(asdict(entry)))
            if (manifest["registry_entry"] != expected_entry or manifest["method_id"] != method
                    or manifest["planner_configuration"] != expected_config
                    or manifest["backend"] != "fast-integrated-v1"
                    or manifest["docker_image_id"] != STANDARD_IMAGE
                    or manifest["planning_wall_time_cap_s"] != 5 or manifest["max_macros"] != 64
                    or manifest["purpose"] != ("benchmark_development_only" if dry_check else "phase6_formal")):
                raise ValueError("Frozen run manifest mismatch")
            shared = {key: manifest[key] for key in
                      ("registry_entry", "config", "seeds", "backend", "deadline_s", "route_graph", "metric_schema")}
            if common is not None and shared != common:
                raise ValueError("Methods do not share the same instance/backend/graph/metrics")
            common = shared
            events = [json.loads(line) for line in (path / "events.jsonl").read_text().splitlines()]
            initial = next(event["payload"] for event in events if event["event_type"] == "forecast_issued")
            if first_forecast is not None and initial != first_forecast:
                raise ValueError("Methods do not share the initial issued forecast")
            first_forecast = initial
            rows.append(dict(instance_id=entry.instance_id, family=entry.family, method=method, **summary))
    if set(root.rglob("summary.json")) != expected_paths:
        raise ValueError("Unexpected/duplicate result cells")
    return rows


def method_summary(rows):
    successes = sum(row[PRIMARY_METRIC] for row in rows)
    work = [w for row in rows for w in row["planning_work"] if w is not None]
    return dict(n=len(rows), successes=successes, success_estimate=successes / len(rows),
                success_ci95=wilson(successes, len(rows)),
                terminations={t.value: sum(r["termination"] == t.value for r in rows) for t in Termination},
                reasons=dict(Counter(r["termination_reason"] for r in rows)),
                secondary={field: describe(r[field] for r in rows) for field in SECONDARY},
                delivery_success_conditioned={field: describe(r[field] for r in rows if r[PRIMARY_METRIC])
                                              for field in DELIVERY},
                planning_latency_per_call_ms=describe(v for r in rows for v in r["planning_latency_ms"]),
                wall_cap_unknowns=sum(r["termination_reason"] == "planning_wall_time_cap" for r in rows),
                budget_exhausted_calls=sum(bool(w["budget_exhausted"]) for w in work),
                search_work={field: describe(w[field] for w in work if w[field] is not None)
                             for field in ("expanded_states", "simulations", "rollout_steps", "unique_mode_sequences")})


def contrast(rows, left, right):
    cells = {(r["instance_id"], r["method"]): r for r in rows}
    pairs = [(r, cells[r["instance_id"], right]) for r in rows if r["method"] == left]
    counts = Counter((a[PRIMARY_METRIC], b[PRIMARY_METRIC]) for a, b in pairs)
    def groups(field, *, joint=False):
        return [[a[field] - b[field] for a, b in pairs if a["family"] == family
                 and (not joint or (a[PRIMARY_METRIC] and b[PRIMARY_METRIC]))] for family in FAMILIES]
    return dict(left=left, right=right, n=len(pairs),
                both_success=counts[True, True], left_only_success=counts[True, False],
                right_only_success=counts[False, True], neither_success=counts[False, False],
                success_difference=paired_ci(groups(PRIMARY_METRIC)),
                p_exact=mcnemar_exact(counts[True, False], counts[False, True]),
                secondary={field: paired_ci(groups(field)) for field in SECONDARY},
                joint_success_n=counts[True, True],
                joint_success_delivery={field: paired_ci(groups(field, joint=True)) for field in DELIVERY},
                family_success_difference={family: dict(n=sum(a["family"] == family for a, _ in pairs),
                    left_only=sum(a["family"] == family and a[PRIMARY_METRIC] and not b[PRIMARY_METRIC] for a, b in pairs),
                    right_only=sum(a["family"] == family and b[PRIMARY_METRIC] and not a[PRIMARY_METRIC] for a, b in pairs))
                    for family in FAMILIES})


def analyze(rows):
    comparisons = {name: contrast(rows, "thr", name) for name in COMPARATORS}
    adjusted = holm({name: value["p_exact"] for name, value in comparisons.items()})
    for name, value in comparisons.items():
        value.update(p_holm=adjusted[name], reject_at_05=adjusted[name] <= .05)
    return dict(protocol=PROTOCOL_ID, n_instances=32, formal_runs=len(rows), confidence=.95,
                overall={method: method_summary([r for r in rows if r["method"] == method]) for method in PLANNER_NAMES},
                families={family: {method: method_summary([r for r in rows if r["method"] == method and r["family"] == family])
                                   for method in PLANNER_NAMES} for family in FAMILIES},
                thr_comparisons=comparisons, forward_minus_static=contrast(rows, "forward", "static"))


def report_markdown(result):
    lines = ["# Phase 6 frozen formal results", "", "32 matched entries × 6 methods = 192 runs; no OOD or replicates.", "",
             "| Method | Success | Wilson 95% CI |", "|---|---:|---:|"]
    for method, value in result["overall"].items():
        lo, hi = value["success_ci95"]
        lines.append(f"| {method} | {value['successes']}/32 ({value['success_estimate']:.1%}) | {lo:.1%}–{hi:.1%} |")
    lines += ["", "| Family | " + " | ".join(PLANNER_NAMES) + " |", "|---|" + "---:|" * 6]
    for family, methods in result["families"].items():
        lines.append("| " + family + " | " + " | ".join(f"{methods[m]['successes']}/8" for m in PLANNER_NAMES) + " |")
    lines += ["", "| THR minus comparator | Δ pp (paired 95% CI) | THR-only / other-only | exact p | Holm p | joint successes |",
              "|---|---:|---:|---:|---:|---:|"]
    for method, value in result["thr_comparisons"].items():
        d = value["success_difference"]
        lines.append(f"| {method} | {100*d['mean']:.2f} [{100*d['ci95'][0]:.2f}, {100*d['ci95'][1]:.2f}] | "
                     f"{value['left_only_success']} / {value['right_only_success']} | {value['p_exact']:.6g} | "
                     f"{value['p_holm']:.6g} | {value['joint_success_n']} |")
    lines += ["", "| Termination | " + " | ".join(PLANNER_NAMES) + " |", "|---|" + "---:|" * 6]
    for termination in Termination:
        lines.append("| " + termination.value + " | " + " | ".join(str(result["overall"][m]["terminations"][termination.value]) for m in PLANNER_NAMES) + " |")
    lines += ["", "| Mean (all runs unless delivery) | " + " | ".join(PLANNER_NAMES) + " |", "|---|" + "---:|" * 6]
    for field in SECONDARY + DELIVERY:
        values = [result["overall"][m]["secondary" if field in SECONDARY else "delivery_success_conditioned"][field] for m in PLANNER_NAMES]
        lines.append("| " + field + " | " + " | ".join("null" if v["mean"] is None else f"{v['mean']:.3f} (n={v['n']})" for v in values) + " |")
    lines += ["", "| Paired delivery time: THR minus comparator | Joint-success n | Mean seconds [95% CI] |", "|---|---:|---:|"]
    for method, value in result["thr_comparisons"].items():
        d = value["joint_success_delivery"]["delivery_time_s"]
        rendered = "null" if d["mean"] is None else f"{d['mean']:.3f} [{d['ci95'][0]:.3f}, {d['ci95'][1]:.3f}]"
        lines.append(f"| {method} | {d['n']} | {rendered} |")
    lines += ["", "CIs for differences are pointwise stratified paired percentile bootstrap descriptions.",
              "No equivalence claim follows from nonsignificance or a degenerate observed-pair CI.",
              "Delivery time is success-conditioned; low all-run resources can reflect early failure.",
              "Full family intervals, descriptive distributions, reasons, search diagnostics and all secondary paired CIs: `analysis.json`."]
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("dry-check", "formal"))
    args = parser.parse_args(argv)
    dry = args.mode == "dry-check"
    root = output_path(DRY_ROOT if dry else FORMAL_ROOT)
    rows = load_complete(root, dry_check=dry)
    if dry:
        print(canonical(dict(development_runs=len(rows), formal_planner_invocations=0,
                             schema_and_shared_inputs="passed")))
    else:
        result = analyze(rows)
        with (root / "analysis.json").open("x") as stream:
            stream.write(canonical(result) + "\n")
        with (root / "analysis.md").open("x") as stream:
            stream.write(report_markdown(result))
        print(report_markdown(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
