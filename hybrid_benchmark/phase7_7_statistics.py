"""Pointwise descriptive intervals; repeated regime conditions stay clustered."""
import argparse
from collections import Counter, defaultdict
from dataclasses import asdict
import json
import gzip
import pickle
from pathlib import Path
import random
from .benchmark_metrics import PRIMARY_METRIC
from .logging import canonical, output_path
from .phase6_runner import STANDARD_IMAGE, _save, validate_summary
from .phase6_statistics import SECONDARY, describe, method_summary, quantile, wilson
from .phase7_7_sets import (ROOT, PROTOCOL_ID, BUDGET_METHODS, REGIME_METHODS, STATES,
    SIMULATIONS, DEADLINES, HAZARDS, planner, scenario, validate_setup)
from .phase7_7_runner import cell_path


def distribution(values):
    values = list(values)
    return dict(describe(values), p90=quantile(values,.9))


def mean_ci(values, clusters, families):
    """Resample base clusters within family, preserving all repeated conditions."""
    if not values:
        return dict(n=0,clusters=0,mean=None,ci95=[None,None])
    grouped = defaultdict(lambda: defaultdict(list))
    for value, cluster, family in zip(values,clusters,families):
        grouped[family][cluster].append(value)
    groups = [list(g.values()) for g in grouped.values()]
    n = len(values)
    mean = sum(values)/n
    result = dict(n=n,clusters=len(set(clusters)),mean=mean,ci95=[mean,mean])
    if any(len({(sum(c),len(c)) for c in g})>1 for g in groups):
        rng = random.Random(7707)
        draws = []
        for _ in range(10000):
            total, count = 0., 0
            for group in groups:
                for _ in group:
                    chosen = group[rng.randrange(len(group))]
                    total += sum(chosen)
                    count += len(chosen)
            draws.append(total/count)
        result["ci95"] = [quantile(draws,.025),quantile(draws,.975)]
    return result


def load_complete():
    root = output_path(ROOT)
    cells = validate_setup()
    batch = json.loads((root / "batch.json").read_text())
    status = json.loads((root / "status.json").read_text())
    if (status != dict(status="complete",completed_runs=912,performance_runs=912) or
        batch["planned_runs"] != 912 or batch["protocol"] != PROTOCOL_ID or
        batch["cells"] != json.loads(canonical([asdict(c) for c in cells])) or batch["repetitions"] != 1):
        raise ValueError("Incomplete or mismatched frozen descriptive matrix")
    rows, paths = [], set()
    for c in cells:
        common, first_forecast = None, None
        g = scenario(c)
        for method in c.methods:
            path = cell_path(root,c,method)
            paths.add(path / "summary.json")
            r = json.loads((path / "summary.json").read_text())
            m = json.loads((path / "manifest.json").read_text())
            resources = json.loads((path / "resources.json").read_text())
            validate_summary(r)
            if (m["planner_configuration"] != json.loads(canonical(planner(method).configuration)) or
                m["config"] != json.loads(canonical(g.scenario)) or
                m["registry_entry"] != json.loads(canonical(c.entry)) or
                m["route_graph"] != json.loads(canonical(g.graph)) or m["method_id"] != method or
                m["docker_image_id"] != STANDARD_IMAGE or m["planning_wall_time_cap_s"] != 5 or m["max_macros"] != 64 or
                m["purpose"] != f"phase7_7_{c.suite}_descriptive" or len(resources) != r["planning_calls"]):
                raise ValueError("Configuration / resource mismatch")
            shared = {k:m[k] for k in ("config","seeds","backend","deadline_s","route_graph","metric_schema")}
            if common is not None and common != shared:
                raise ValueError("Methods have different scenario/backend/forecast inputs")
            common = shared
            events = [json.loads(line) for line in (path / "events.jsonl").read_text().splitlines()]
            initial = next(e["payload"] for e in events if e["event_type"]=="forecast_issued")
            if first_forecast is not None and first_forecast != initial:
                raise ValueError("Initial forecast mismatch")
            first_forecast = initial
            decisions = [e["payload"] for e in events if e["event_type"]=="planner_decision"]
            executions = [e["payload"] for e in events if e["event_type"]=="execution_result"]
            if len(decisions) != r["planning_calls"]:
                raise ValueError("Decision event mismatch")
            durations = {e["segment_id"]:e["end_time"]-e["start_time"] for e in executions}
            cap = sum(d["reason"]=="planning_wall_time_cap" or
                      (method.startswith("bm_mcts") and d["diagnostics"]["budget_exhausted"] and
                       d["diagnostics"]["simulations"]<planner(method).configuration.simulations)
                      for d in decisions)
            call_ratios, macro_ratios = [], []
            for latency, resource, d in zip(r["planning_latency_ms"],resources,decisions):
                slack = resource["deadline_slack_s"]
                if slack>0:
                    call_ratios.append(latency/1000/slack)
                duration = durations.get(d["macro"]["segment_id"],0) if d["macro"] else 0
                if duration>0:
                    macro_ratios.append(latency/1000/duration)
            typical = quantile([d for d in durations.values() if d>0],.5)
            rows.append(dict(suite=c.suite,instance_id=c.entry.instance_id,base_id=c.base_id,
                family=c.entry.family,topology=c.entry.topology,scale=c.entry.scale,
                deadline_factor=c.deadline_factor,hazard_factor=c.hazard_factor,method=method,
                path=str(path),resources=resources,cap_calls=cap,decision_counts=dict(Counter(d["status"] for d in decisions)),
                decision_reasons=dict(Counter(d["reason"] for d in decisions)),
                decision_sequence=[dict(status=d["status"],reason=d["reason"]) for d in decisions],
                first_solution=decisions[0]["status"]=="ACTION",any_solution=any(d["status"]=="ACTION" for d in decisions),
                latency_to_slack=call_ratios,latency_to_macro=macro_ratios,
                latency_to_typical_macro=[t/1000/typical for t in r["planning_latency_ms"]] if typical else [],
                **r))
    if set(root.rglob("summary.json")) != paths:
        raise ValueError("Unexpected or missing performance cells")
    return rows


def semantics(row):
    term,reason = row["termination"],row["termination_reason"]
    if term=="DELIVERY_SUCCESS":
        return "DELIVERY_SUCCESS"
    if reason in ("planning_wall_time_cap","mcts_wall_time_cap"):
        return "WALL_TIME_UNKNOWN"
    if term=="NOT_VIABLE":
        return "CERTIFIED_NOT_VIABLE" if row["method"].startswith("thr_v2") else "NOT_VIABLE"
    if reason=="state_limit_reached":
        return "STATE_LIMIT_UNKNOWN"
    if reason=="forecast_horizon_insufficient":
        return "HORIZON_UNKNOWN"
    if reason=="no_complete_sequence_sampled":
        return "NO_COMPLETE_SEQUENCE_SAMPLED_UNKNOWN"
    if term in ("EXECUTION_FAILURE","DEADLINE_EXPIRED","ENERGY_EXHAUSTED"):
        return "WITNESS_RUNTIME_FAILURE" if row["method"].startswith("thr_v2") and row["any_solution"] else "RUNTIME_FAILURE"
    return term


def summarize(rows):
    out = method_summary(rows)
    clustered = rows[0]["suite"]=="regime" and len({r["instance_id"] for r in rows})>len({r["base_id"] for r in rows})
    if clustered:
        ci = mean_ci([r[PRIMARY_METRIC] for r in rows],[r["base_id"] for r in rows],[r["family"] for r in rows])
        out["success_ci95"] = ci["ci95"]
    out["ci_method"] = "family-stratified base-cluster bootstrap" if clustered else "Wilson"
    out["independent_bases"] = len({r["base_id"] for r in rows})
    out["planning_latency_per_call_ms"] = distribution(t for r in rows for t in r["planning_latency_ms"])
    for f in ("planning_latency_total_ms","planning_latency_max_ms"):
        out["secondary"][f] = distribution(r[f] for r in rows)
    out["semantic_categories"] = dict(Counter(semantics(r) for r in rows))
    out["semantic_rates"] = {k:v/len(rows) for k,v in out["semantic_categories"].items()}
    out["decision_counts"] = dict(sum((Counter(r["decision_counts"]) for r in rows),Counter()))
    out["decision_reasons"] = dict(sum((Counter(r["decision_reasons"]) for r in rows),Counter()))
    out["cap_calls"] = sum(r["cap_calls"] for r in rows)
    for name,count in (("cap_episodes",sum(r["cap_calls"]>0 for r in rows)),
        ("unknown",sum(r["termination"]=="UNKNOWN" for r in rows)),
        ("first_solution",sum(r["first_solution"] for r in rows)),("any_solution",sum(r["any_solution"] for r in rows)),
        ("air_use",sum(r["air_distance_m"]>0 for r in rows)),("ground_use",sum(r["ground_distance_m"]>0 for r in rows))):
        out[name] = dict(count=count,n=len(rows),rate=count/len(rows))
    for field in ("latency_to_slack","latency_to_macro","latency_to_typical_macro"):
        out[field] = distribution(v for r in rows for v in r[field])
    resource = [x for r in rows for x in r["resources"]]
    fields = ("unique_bellman_states_reported","window_cache_entries","cell_mask_entries","point_cache_entries","shallow_cache_bytes")
    out["resource_observations"] = {f:distribution(x[f] for x in resource if x.get(f) is not None) for f in fields}
    out["state_budget_utilization"] = distribution(x["unique_bellman_states_reported"]/x["state_budget"]
        for x in resource if x.get("unique_bellman_states_reported") is not None)
    out["window_work_totals"] = dict(sum((Counter(x.get("window_work",{})) for x in resource),Counter()))
    return out


def comparison(rows,left,right):
    lookup = {(r["instance_id"],r["method"]):r for r in rows}
    pairs = [(r,lookup[r["instance_id"],right]) for r in rows if r["method"]==left]
    def estimate(field, joint=False):
        ps = [(a,b) for a,b in pairs if not joint or (a[PRIMARY_METRIC] and b[PRIMARY_METRIC])]
        return mean_ci([a[field]-b[field] for a,b in ps],[a["base_id"] for a,b in ps],[a["family"] for a,b in ps])
    return dict(left=left,right=right,pairs=len(pairs),success_difference=estimate(PRIMARY_METRIC),
        left_only=sum(a[PRIMARY_METRIC] and not b[PRIMARY_METRIC] for a,b in pairs),
        right_only=sum(b[PRIMARY_METRIC] and not a[PRIMARY_METRIC] for a,b in pairs),
        joint_success_n=sum(a[PRIMARY_METRIC] and b[PRIMARY_METRIC] for a,b in pairs),
        joint_success_delivery=estimate("delivery_time_s",True),
        secondary={f:estimate(f) for f in SECONDARY})


def migration(rows):
    lookup = {(r["instance_id"],r["method"]):r for r in rows}
    output = []
    for low in STATES[:-1]:
        for high in STATES:
            if high<=low:
                continue
            selected = [r for r in rows if r["method"]==f"thr_v2_s{low}" and r["termination_reason"]=="state_limit_reached"]
            cases = []
            for r in selected:
                target = lookup[r["instance_id"],f"thr_v2_s{high}"]
                with gzip.open(Path(r["path"]) / "public_inputs.pkl.gz","rb") as stream:
                    low_calls = pickle.load(stream)
                with gzip.open(Path(target["path"]) / "public_inputs.pkl.gz","rb") as stream:
                    high_calls = pickle.load(stream)
                index = len(low_calls)-1
                same = index<len(high_calls) and low_calls[index]==high_calls[index]
                cut = target["decision_sequence"][index] if same else None
                cases.append(dict(instance_id=r["instance_id"],family=r["family"],topology=r["topology"],scale=r["scale"],
                    destination=semantics(target),reason=target["termination_reason"],
                    source_unknown_call=index,source_unknown_sim_time=low_calls[-1][0].sim_time,
                    same_public_unknown_input_observed=same,higher_decision_at_unknown_input=cut,
                    higher_any_solution=target["any_solution"],higher_planning_calls=target["planning_calls"]))
            output.append(dict(low=low,high=high,n=len(selected),destinations=dict(Counter(c["destination"] for c in cases)),cases=cases))
    return output


def analyze(rows):
    budget = [r for r in rows if r["suite"]=="budget"]
    regime = [r for r in rows if r["suite"]=="regime"]
    pairs = [(f"thr_v2_s{x}","thr_v2_s1000") for x in STATES[1:]] + [("thr_v2_s12000","thr_v2_s3000")]
    pairs += [(f"bm_mcts_n{x}","bm_mcts_n64") for x in SIMULATIONS[1:]] + [("thr_v2_s3000","bm_mcts_n256")]
    r_pairs = [("thr_v2_s3000",m) for m in REGIME_METHODS if m!="thr_v2_s3000"] + [("forward","static")]
    per_cell = {}
    for d in DEADLINES:
        for h in HAZARDS:
            rs = [r for r in regime if r["deadline_factor"]==d and r["hazard_factor"]==h]
            per_cell[f"d{d}-h{h}"] = dict(methods={m:summarize([r for r in rs if r["method"]==m]) for m in REGIME_METHODS},
                comparisons=[comparison(rs,*p) for p in r_pairs],
                families={f:{m:summarize([r for r in rs if r["method"]==m and r["family"]==f])
                    for m in REGIME_METHODS} for f in sorted({r["family"] for r in rs})})
    out = dict(protocol=PROTOCOL_ID,label="fresh_exploratory_descriptive_mechanism",runs=len(rows),
        budget={m:summarize([r for r in budget if r["method"]==m]) for m in BUDGET_METHODS},
        budget_comparisons=[comparison(budget,*p) for p in pairs],state_migrations=migration(budget),
        regime={m:summarize([r for r in regime if r["method"]==m]) for m in REGIME_METHODS},
        regime_comparisons=[comparison(regime,*p) for p in r_pairs],regime_cells=per_cell,
        breakdown={suite:{field:{str(value):{m:summarize([r for r in rows if r["suite"]==suite and
            r[field]==value and r["method"]==m]) for m in methods} for value in sorted({r[field] for r in rows if r["suite"]==suite})}
            for field in ("family","topology","scale")} for suite,methods in (("budget",BUDGET_METHODS),("regime",REGIME_METHODS))})
    v = out["budget"]["thr_v2_s12000"]
    migrated = next(x for x in out["state_migrations"] if x["low"]==1000 and x["high"]==12000)
    fraction = 1-migrated["destinations"].get("STATE_LIMIT_UNKNOWN",0)/migrated["n"] if migrated["n"] else None
    checks = dict(resolves_at_least_90_percent=fraction is not None and fraction>=.9,
        largest_state_unknown_at_most_5_percent=v["semantic_categories"].get("STATE_LIMIT_UNKNOWN",0)/32<=.05,
        no_wall_caps=v["cap_calls"]==0,p90_at_most_500ms=v["planning_latency_per_call_ms"]["p90"]<=500,
        max_at_most_1s=v["planning_latency_per_call_ms"]["max"]<=1000,
        slack_ratio_at_most_5_percent=v["latency_to_slack"]["p90"]<=.05,
        macro_ratio_at_most_20_percent=v["latency_to_macro"]["p90"]<=.2 if v["latency_to_macro"]["p90"] is not None else False)
    out["state_space_gate"] = dict(checks=checks,passed=all(checks.values()),state_unknown_resolved_fraction=fraction,
        memory_note="shallow cache proxy only; no Bellman heap/onboard RSS measurement")
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("summarize",))
    p.parse_args()
    rows = load_complete()
    _save(output_path(ROOT) / "analysis.json",analyze(rows))
    print(canonical(dict(rows=len(rows),analysis="analysis.json")))


if __name__ == "__main__":
    main()
