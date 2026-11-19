"""Frozen matched confirmation analysis; no planner invocations or tuning."""
import argparse
from collections import Counter
from dataclasses import asdict
import json
import random

from .benchmark_metrics import PRIMARY_METRIC
from .benchmark_registry import FAMILIES, TOPOLOGIES
from .logging import canonical, output_path
from .phase6_runner import STANDARD_IMAGE, _save, validate_summary
from .phase6_statistics import SECONDARY, DELIVERY, describe, holm, mcnemar_exact, method_summary, quantile, wilson
from .phase7_6_runner import cell_path, compare_runtime
from .phase7_6_sets import DRY_ROOT, METHODS, PROTOCOL_ID, ROOT, configuration, validate_setup


def load_complete():
    root = output_path(ROOT)
    selected = validate_setup()
    batch = json.loads((root / "batch.json").read_text())
    status = json.loads((root / "status.json").read_text())
    if (status != dict(status="complete",primary_runs=3360,completed_runs=3360) or
            batch["protocol"] != PROTOCOL_ID or batch["methods"] != list(METHODS) or
            batch["cells"] != json.loads(canonical([dict(suite=s,entry=asdict(e)) for s,e in selected])) or
            batch["repetitions"] != 1 or batch["planned_runs"] != 3360):
        raise ValueError("Incomplete/invalid frozen batch; no inferential analysis")
    rows, paths, regression = [], set(), []
    for suite, entry in selected:
        common, initial = None, None
        for method in METHODS:
            path = cell_path(root,suite,entry,method)
            paths.add(path / "summary.json")
            r = json.loads((path / "summary.json").read_text())
            m = json.loads((path / "manifest.json").read_text())
            validate_summary(r)
            if (m["registry_entry"] != json.loads(canonical(entry)) or m["method_id"] != method or
                    m["planner_configuration"] != json.loads(canonical(configuration(method))) or
                    m["docker_image_id"] != STANDARD_IMAGE or m["backend"] != "fast-integrated-v1" or
                    m["purpose"] != f"phase7_6_{suite}_confirmatory" or
                    m["planning_wall_time_cap_s"] != 5 or m["max_macros"] != 64):
                raise ValueError("Frozen run configuration mismatch")
            shared = {k:m[k] for k in ("registry_entry","config","seeds","backend","deadline_s","route_graph","metric_schema")}
            if common is not None and common != shared:
                raise ValueError("Methods do not share benchmark inputs")
            common = shared
            events = [json.loads(line) for line in (path / "events.jsonl").read_text().splitlines()]
            forecast = next(e["payload"] for e in events if e["event_type"]=="forecast_issued")
            if initial is not None and forecast != initial:
                raise ValueError("Different initial issued forecasts")
            initial = forecast
            decisions = [e["payload"] for e in events if e["event_type"]=="planner_decision"]
            if len(decisions) != r["planning_calls"]:
                raise ValueError("Missing decision events")
            rows.append(dict(suite=suite,instance_id=entry.instance_id,family=entry.family,
                             topology=entry.topology,scale=entry.scale,method=method,
                             first_plan_cap=decisions[0]["reason"]=="planning_wall_time_cap",
                             graph_vertices=len(m["route_graph"]["vertices"]),graph_arcs=len(m["route_graph"]["arcs"]),**r))
        regression.append(compare_runtime(path.parent))
    if set(root.rglob("summary.json")) != paths:
        raise ValueError("Unexpected/duplicate result cells")
    return rows,dict(entries=len(regression),**{key:sum(r[key] for r in regression) for key in regression[0]})


def cap_calls(row):
    if row["method"]=="bm_mcts":
        return sum(w is not None and w["budget_exhausted"] and w["simulations"]<256 for w in row["planning_work"])
    return int(row["termination_reason"]=="planning_wall_time_cap")


def rates(rows):
    out = method_summary(rows)
    out["planning_latency_per_call_ms"]["p90"] = quantile([t for r in rows for t in r["planning_latency_ms"]],.9)
    for field in ("planning_latency_total_ms","planning_latency_max_ms"):
        out["secondary"][field]["p90"] = quantile([r[field] for r in rows],.9)
    for name, count in (("episode_cap",sum(cap_calls(r)>0 for r in rows)),
                        ("unknown",sum(r["termination"]=="UNKNOWN" for r in rows)),
                        ("first_plan_cap",sum(r["first_plan_cap"] for r in rows))):
        out[name] = dict(count=count,n=len(rows),estimate=count/len(rows),ci95=wilson(count,len(rows)))
    out["cap_calls"] = sum(cap_calls(r) for r in rows)
    out["null_expanded_counters"] = sum(w is None or w["expanded_states"] is None for r in rows for w in r["planning_work"])
    out["mcts_completed_256_calls"] = sum(w is not None and w["simulations"]==256 for r in rows for w in r["planning_work"])
    return out


def group_pairs(pairs):
    return [[p for p in pairs if (p[0]["family"],p[0]["topology"],p[0]["scale"])==(f,t,s)]
            for f in FAMILIES for t in TOPOLOGIES for s in sorted({a["scale"] for a,b in pairs})]


def paired_many(groups,fields):
    """Identical index draws reused across secondary fields; no simulation RNG."""
    groups = [g for g in groups if g]
    n = sum(map(len,groups))
    if not n:
        return {field:dict(n=0,mean=None,ci95=[None,None]) for field in fields}
    values = {field:[[a[field]-b[field] for a,b in g] for g in groups] for field in fields}
    output, active = {}, []
    for field,gs in values.items():
        mean = sum(map(sum,gs))/n
        output[field] = dict(n=n,mean=mean,ci95=[mean,mean])
        if any(len(set(g))>1 for g in gs):
            active.append(field)
    if active:
        rng = random.Random(7606)
        draws = {field:[] for field in active}
        for _ in range(10000):
            # Count indices once; equivalent to independently summing that exact
            # ordered resample for each field, without redrawing RNG per metric.
            weights = []
            for g in groups:
                counts = [0]*len(g)
                for _ in g:
                    counts[rng.randrange(len(g))] += 1
                weights.append(counts)
            for field in active:
                draws[field].append(sum(sum(w*v for w,v in zip(ws,vs))
                                           for ws,vs in zip(weights,values[field]))/n)
        for field in active:
            output[field]["ci95"] = [quantile(draws[field],.025),quantile(draws[field],.975)]
    return output


def contrast(rows,left,right,*,resources=True):
    lookup = {(r["instance_id"],r["method"]):r for r in rows}
    pairs = [(a,lookup[a["instance_id"],right]) for a in rows if a["method"]==left]
    counts = Counter((a[PRIMARY_METRIC],b[PRIMARY_METRIC]) for a,b in pairs)
    # Derived computational outcomes are local analysis fields only.
    pairs = [(dict(a,cap=int(cap_calls(a)>0),unknown=int(a["termination"]=="UNKNOWN")),
              dict(b,cap=int(cap_calls(b)>0),unknown=int(b["termination"]=="UNKNOWN"))) for a,b in pairs]
    fields = (PRIMARY_METRIC,"cap","unknown") + (SECONDARY if resources else ())
    estimates = paired_many(group_pairs(pairs),fields)
    out = dict(left=left,right=right,n=len(pairs),both_success=counts[True,True],
               left_only_success=counts[True,False],right_only_success=counts[False,True],
               neither_success=counts[False,False],success_difference=estimates.pop(PRIMARY_METRIC),
               p_exact=mcnemar_exact(counts[True,False],counts[False,True]),secondary=estimates)
    for field in ("cap","unknown"):
        positive = sum(a[field]>b[field] for a,b in pairs)
        negative = sum(a[field]<b[field] for a,b in pairs)
        out[field+"_comparison"] = dict(v2_only=positive,other_only=negative,p_exact=mcnemar_exact(positive,negative))
    if resources:
        joint = [(a,b) for a,b in pairs if a[PRIMARY_METRIC] and b[PRIMARY_METRIC]]
        out["joint_success_delivery"] = paired_many(group_pairs(joint),DELIVERY)
    return out


def adoption_gate(nominal,stress,overall,stress_tests,regression):
    v2,v1 = overall["stress"]["thr_v2"],overall["stress"]["thr"]
    checks = dict(runtime_regression=regression["equal_decisions"]==regression["comparable_decisions"],
        success_not_lower=all(overall[s]["thr_v2"]["successes"]>=overall[s]["thr"]["successes"] for s in ("nominal","stress")),
        median_p90_improve=all(overall[s]["thr_v2"]["planning_latency_per_call_ms"][key]<overall[s]["thr"]["planning_latency_per_call_ms"][key]
                              for s in ("nominal","stress") for key in ("median","p90")),
        cap_unknown_reduced=all(v1[field]["count"]>0 and v2[field]["count"]<=v1[field]["count"]/2 and
                               stress_tests[field]["p_holm"]<=.05 and stress_tests[field]["v2_only"]<stress_tests[field]["other_only"]
                               for field in ("episode_cap","unknown")),
        scale_caps_low=all(sum(cap_calls(r)>0 for r in stress if r["method"]=="thr_v2" and r["scale"]==scale)/48<=.05 for scale in (2,3)))
    # Retain every reverse success pair for interpretation, including wall tails.
    reverse = [r["instance_id"] for r in nominal+stress if r["method"]=="thr" and r[PRIMARY_METRIC] and
               not next(a[PRIMARY_METRIC] for a in nominal+stress if a["instance_id"]==r["instance_id"] and a["method"]=="thr_v2")]
    return dict(checks=checks,passed=all(checks.values()) and not reverse,reverse_success_pairs=reverse,
                interpretation="empirical adoption check; not population noninferiority")


def analyze(rows,regression):
    pools = {s:[r for r in rows if r["suite"]==s] for s in ("nominal","stress")}
    overall = {s:{m:rates([r for r in pool if r["method"]==m]) for m in METHODS} for s,pool in pools.items()}
    comparisons = {s:{m:contrast(pool,"thr_v2",m) for m in METHODS if m!="thr_v2"} for s,pool in pools.items()}
    primary = ("forward","thr","thr_ground")
    corrected = holm({m:comparisons["nominal"][m]["p_exact"] for m in primary})
    for s,cs in comparisons.items():
        for m,c in cs.items():
            c["inferential"] = s=="nominal" and m in primary
            c["p_holm"] = corrected.get(m) if c["inferential"] else None
            if not c["inferential"]:
                c["p_exact"] = None
    compute = {field:dict(comparisons["stress"]["thr"][key+"_comparison"])
               for field,key in (("episode_cap","cap"),("unknown","unknown"))}
    adjusted = holm({field:c["p_exact"] for field,c in compute.items()})
    for field,c in compute.items():
        c["p_holm"] = adjusted[field]
    breakdown = {s:{axis:{str(value):{m:rates([r for r in pool if r[axis]==value and r["method"]==m]) for m in METHODS}
                          for value in sorted({r[axis] for r in pool})}
                    for axis in ("family","topology","scale")} for s,pool in pools.items()}
    return dict(protocol=PROTOCOL_ID,unique_entries=480,primary_runs=len(rows),nominal_n=384,stress_n=96,
                overall=overall,comparisons=comparisons,stress_compute_tests=compute,breakdown=breakdown,
                runtime_regression=regression,adoption=adoption_gate(pools["nominal"],pools["stress"],overall,compute,regression),
                static_to_forward={s:contrast(pool,"forward","static",resources=False) for s,pool in pools.items()})


def report(result):
    lines = ["# Fresh THR-v2 confirmation", "", "Nominal n384 and independent stress n96; 3360 runs; no pooled primary analysis.", ""]
    for suite in ("nominal","stress"):
        lines += [f"## {suite}","","| Method | Success [Wilson95%CI] | Cap / UNKNOWN | Decide p50 / p90 / max ms | Episode total mean / max ms |", "|---|---:|---:|---:|---:|"]
        for m,v in result["overall"][suite].items():
            ci=v["success_ci95"]; t=v["planning_latency_per_call_ms"]; e=v["secondary"]["planning_latency_total_ms"]
            lines.append(f"| {m} | {v['successes']}/{v['n']} [{ci[0]:.1%},{ci[1]:.1%}] | {v['episode_cap']['count']} / {v['unknown']['count']} | {t['median']:.1f} / {t['p90']:.1f} / {t['max']:.1f} | {e['mean']:.1f} / {e['max']:.1f} |")
        lines += ["","| v2 minus comparator | Difference pp [pointwise paired95%CI] | v2-only / other-only | Exact p | Holm p (inferential only) |", "|---|---:|---:|---:|---:|"]
        for m,c in result["comparisons"][suite].items():
            d=c["success_difference"]
            hp="descriptive" if c["p_holm"] is None else f"{c['p_holm']:.6g}"
            p="—" if c["p_exact"] is None else f"{c['p_exact']:.6g}"
            lines.append(f"| {m} | {100*d['mean']:.2f} [{100*d['ci95'][0]:.2f},{100*d['ci95'][1]:.2f}] | {c['left_only_success']} / {c['right_only_success']} | {p} | {hp} |")
        lines += ["","| Termination | " + " | ".join(METHODS)+" |","|---|"+"---:|"*7]
        for term in result["overall"][suite]["thr_v2"]["terminations"]:
            lines.append("| "+term+" | "+" | ".join(str(result["overall"][suite][m]["terminations"][term]) for m in METHODS)+" |")
    lines += ["","Stress compute tests: `"+canonical(result["stress_compute_tests"])+"`", "",
              "Runtime regression: `"+canonical(result["runtime_regression"])+"`", "",
              "Adoption gate: `"+canonical(result["adoption"])+"`", "",
              "MCTS/A*/Static and all stress task comparisons are descriptive, regardless of raw p. CIs do not establish equivalence.",
              "All-run resources include early stops; delivery times are censored on failures. Full breakdowns and secondary paired CIs: analysis.json."]
    return "\n".join(lines)+"\n"


def main():
    rows,regression = load_complete()
    result = analyze(rows,regression)
    root = output_path(ROOT)
    _save(root / "analysis.json",result)
    with (root / "analysis.md").open("x") as file:
        file.write(report(result))
    print(report(result))


if __name__ == "__main__":
    main()
