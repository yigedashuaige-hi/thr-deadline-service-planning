"""Independent raw/statistical audit. No production analysis loaders or planners.

Expected cells/configuration are transcribed from the frozen protocols. Shared
generator/geometry helpers are used only to reconcile public scenario values;
all raw metrics, matching, intervals, tests and exports are independently derived.
"""
import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack
from dataclasses import asdict, replace
import csv
import gzip
import itertools
import json
import math
import os
from pathlib import Path
import pickle
import random
import statistics
import sys
from unittest.mock import patch

OUT=Path("results/phase8b-codex3-audit-20261020-v1")
P76=Path("results/phase7_6-confirmatory-20261003")
P77=Path("results/phase7_7-mechanism-20261003")
C1=Path("results/phase8b-fast-only-20261020-v1")
FAMILIES=("control","dynamic_multi_route","cross_modal","transition_constrained")
TOPOLOGIES=("parallel","ladder")
METHODS=("static","forward","hybrid_astar","bm_mcts","thr","thr_v2","thr_ground")
BM=tuple(f"thr_v2_s{n}" for n in (1000,3000,12000))+tuple(f"bm_mcts_n{n}" for n in (64,256,1024))
RM=("static","forward","bm_mcts_n256","thr_v2_s3000","thr_ground")
PRIMARY="delivery_before_deadline_success"
SECONDARY=("energy_used_j","hazard_exposure_s","ground_distance_m","air_distance_m","transition_distance_m",
 "completed_mode_transitions","transition_attempts","rejected_or_failed_transitions","execution_failure_count",
 "macro_count","planning_calls","planning_latency_total_ms","planning_latency_max_ms")
TERMS=("DELIVERY_SUCCESS","NOT_VIABLE","UNKNOWN","EXECUTION_FAILURE","DEADLINE_EXPIRED",
       "ENERGY_EXHAUSTED","MACRO_LIMIT","PLANNER_STOP")
IMAGE="sha256:bfccb67d3ec25092f63e3cf743062a3319e11a42e21e34b6d2dbaaca44a57c22"


def read(path):
    return json.loads(Path(path).read_text())


def save(name,value):
    OUT.mkdir(parents=True,exist_ok=True)
    with (OUT/name).open("x") as f:
        json.dump(value,f,indent=2,sort_keys=True,allow_nan=False)
        f.write("\n")


def csv_save(name,rows):
    rows=list(rows)
    with (OUT/name).open("x",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
        w.writeheader()
        w.writerows({k:json.dumps(v,sort_keys=True) if isinstance(v,(dict,list,tuple)) else v for k,v in r.items()} for r in rows)


def check(condition, message):
    if not condition:
        raise ValueError(message)


def close(a,b):
    return math.isclose(a,b,rel_tol=1e-10,abs_tol=1e-9)


def expected():
    cells=[]
    for suite,count,base in (("nominal",96,1000000),("stress",24,2000000)):
        for f,family in enumerate(FAMILIES):
            for i in range(count):
                k=base+10000*f+4*i
                entry=dict(instance_id=f"phase7.6-confirmation-v1/{suite}/{family}/{i:04d}",
                    split="held-out-formal-candidate",family=family,topology=TOPOLOGIES[i%2],
                    seeds=dict(zip(("layout","hazard","forecast_perception","action_transition"),range(k,k+4))),
                    mission_window=(i//2)%3,scale=1 if suite=="nominal" else 2+(i//6)%2,
                    ood_dimension=None,version="dynamic-hybrid-rescue-v2")
                cells.append(dict(phase="7.6",suite=suite,entry=entry,base_id=entry["instance_id"],methods=METHODS))
    for f,family in enumerate(FAMILIES):
        for t,topology in enumerate(TOPOLOGIES):
            for scale in (1,3):
                for r in range(2):
                    i=8*t+4*(scale==3)+r;k=3000000+10000*f+4*i
                    name=f"phase7.7-mechanism-v1/budget/{family}/{i:04d}"
                    entry=dict(instance_id=name,split="benchmark-development",family=family,topology=topology,
                        seeds=dict(zip(("layout","hazard","forecast_perception","action_transition"),range(k,k+4))),
                        mission_window=1,scale=scale,ood_dimension=None,version="dynamic-hybrid-rescue-v2")
                    cells.append(dict(phase="7.7",suite="budget",entry=entry,base_id=name,methods=BM))
            for r in range(2):
                i=2*t+r;k=4000000+10000*f+4*i
                base=f"phase7.7-mechanism-v1/regime/{family}/{i:04d}"
                for d,deadline in enumerate((1.05,1.5,2.25)):
                    for h,hazard in enumerate((.5,1.,1.7)):
                        entry=dict(instance_id=f"{base}-d{d}-h{h}",split="benchmark-development",family=family,
                            topology=topology,seeds=dict(zip(("layout","hazard","forecast_perception","action_transition"),range(k,k+4))),
                            mission_window=1,scale=1,ood_dimension=None,version="dynamic-hybrid-rescue-v2")
                        cells.append(dict(phase="7.7",suite="regime",entry=entry,base_id=base,
                            methods=RM,deadline_factor=deadline,hazard_factor=hazard))
    return cells


def configuration(method):
    if method=="thr_v2" or method.startswith("thr_v2_s"):
        return dict(name="thr_v2",version="thr-v2-exact-windows-v1",state_limit=3000 if method=="thr_v2" else int(method.split("_s")[1]),
            wall_time_cap_s=5.,macro_budget=64,modes=["GROUND","AIR"],replan="after_each_successful_macro_with_actual_observation",
            execution_failure="terminate_on_first_execution_failure")
    base="bm_mcts" if method.startswith("bm_mcts_n") else method
    category=dict(static="internal_mechanism",forward="internal_mechanism",hybrid_astar="literature_adaptation",
        bm_mcts="literature_style_adaptation",thr="main_method",thr_ground="internal_ablation")[base]
    c=dict(name=base,category=category,future_forecast=base not in ("static","hybrid_astar"),
        planning_deadline=base not in ("static","forward"),backward_viability=base in ("thr","thr_ground"),state_limit=3000,
        simulations=0,max_depth=None,exploration=None,rollout_epsilon=None,rollout_temperature=None,search_seed=None,
        reward_energy=None,reward_time=None,leaf_progress=None,rollout_geometry=None,modes=["GROUND"] if base=="thr_ground" else ["GROUND","AIR"],
        wall_time_cap_s=5.,macro_budget=64,replan="after_each_successful_macro_with_actual_observation",
        execution_failure="terminate_on_first_execution_failure",version="paper1-baselines-v1")
    if base=="bm_mcts":
        c.update(state_limit=None,simulations=256 if method==base else int(method.split("_n")[1]),max_depth=64,exploration=math.sqrt(2),
            rollout_epsilon=.15,rollout_temperature=.25,search_seed=1729,reward_energy=.1,reward_time=.05,leaf_progress=.2,rollout_geometry=.5)
    return c


def path_for(c,m):
    e=c["entry"]
    return (P76 if c["phase"]=="7.6" else P77)/c["suite"]/e["family"]/e["instance_id"].split("/")[-1]/m


def scenario_for(c):
    # Pure public generation, not a planner/backend. No production experiment-set loader.
    from .benchmark_generator import generate
    from .benchmark_registry import BenchmarkEntry,Split
    from .scenario import Seeds
    from .benchmark_structure import physical_delivery_times
    e=dict(c["entry"]);e["split"]=Split(e["split"]);e["seeds"]=Seeds(**e["seeds"])
    g=generate(BenchmarkEntry(**e))
    if c["suite"]=="regime":
        s=g.scenario;speed=c["hazard_factor"]
        minimum=physical_delivery_times(g.graph,s.layout,s.robot,s.mission)["hybrid_min_s"]
        regions=tuple(replace(x,fire_active_s=x.fire_active_s/speed,collapse_active_s=x.collapse_active_s/speed,
            fire_growth_per_s=x.fire_growth_per_s*speed) for x in s.hazard.regions)
        g=replace(g,scenario=replace(s,mission=replace(s.mission,deadline_s=minimum*c["deadline_factor"]),
            hazard=replace(s.hazard,regions=regions)))
    return json.loads(json.dumps(asdict(g.scenario))),json.loads(json.dumps(asdict(g.graph)))


def raw_cell(c,method):
    p=path_for(c,method);s=read(p/"summary.json");m=read(p/"manifest.json")
    check(m["registry_entry"]==c["entry"],f"registry {p}")
    check(m["planner_configuration"]==configuration(method),f"configuration {p}")
    check(m["method_id"]==method and m["docker_image_id"]==IMAGE and m["backend"]=="fast-integrated-v1",f"method/backend {p}")
    purpose=f"phase7_6_{c['suite']}_confirmatory" if c["phase"]=="7.6" else f"phase7_7_{c['suite']}_descriptive"
    check(m["purpose"]==purpose and m["config_version"]=="dynamic-hybrid-rescue-v2",f"purpose/version {p}")
    check(m["planning_wall_time_cap_s"]==5 and m["max_macros"]==64 and m["metric_schema"]=="dynamic-hybrid-rescue-metrics-v1",f"budgets {p}")
    check(s["schema_version"]=="dynamic-hybrid-rescue-metrics-v1" and s["primary_metric"]==PRIMARY,f"metrics {p}")
    es=[json.loads(l) for l in (p/"events.jsonl").read_text().splitlines()]
    check([x["sequence"] for x in es]==list(range(len(es))),f"event sequence {p}")
    check(all(x["episode_id"]==s["episode_id"] for x in es),f"episode IDs {p}")
    check(es[-1]["event_type"]=="episode_end" and es[-1]["payload"]==s,f"end record {p}")
    ds=[x for x in es if x["event_type"]=="planner_decision"]
    xs=[x["payload"] for x in es if x["event_type"]=="execution_result"]
    requests=[x for x in es if x["event_type"]=="macro_requested"]
    check(len(ds)==s["planning_calls"]==len(s["planning_latency_ms"])==len(s["planning_work"]),f"planning counts {p}")
    check(len(xs)==len(requests)==s["macro_count"]==sum(x["payload"]["status"]=="ACTION" for x in ds),f"execution counts {p}")
    check([d["payload"]["diagnostics"] for d in ds]==s["planning_work"],f"work event equality {p}")
    check(all(x["failure_reason"] is None for x in xs[:-1]),f"continued after failure {p}")
    check(all(math.isfinite(t) and t>=0 for t in s["planning_latency_ms"]),f"latency {p}")
    check(close(sum(s["planning_latency_ms"]),s["planning_latency_total_ms"]) and max(s["planning_latency_ms"])==s["planning_latency_max_ms"],f"latency totals {p}")
    check(s["deadline_s"]==m["deadline_s"]==m["config"]["mission"]["deadline_s"],f"deadline {p}")
    delivered=next((x["delivery_time"] for x in xs if x["delivery_time"] is not None),None)
    success=bool(xs and xs[-1]["mission_status"]=="SUCCEEDED" and delivered is not None and delivered<=s["deadline_s"]+1e-8)
    check(type(s[PRIMARY]) is bool and s[PRIMARY]==success,f"primary raw {p}")
    check((s["termination"]=="DELIVERY_SUCCESS")==success,f"success termination {p}")
    check(s["delivery_time_s"]==delivered and s["delivery_censored"]==(delivered is None),f"censoring {p}")
    check(s["lateness_s"]==(None if delivered is None else max(0.,delivered-s["deadline_s"])),f"lateness {p}")
    if success:
        last=xs[-1]["actual_mode_trace"][-1]
        target=m["config"]["mission"]["delivery_target"]
        check(last["mode"]=="GROUND" and last["speed_mps"]<=1e-7 and math.dist([last["pose"][k] for k in ("x","y","z")],[target[k] for k in ("x","y","z")])<=m["config"]["mission"]["delivery_radius_m"]+1e-7,f"delivery mode/pose {p}")
        # Inspect the actual final stationary Ground hold, not merely the flag.
        start=len(xs[-1]["actual_mode_trace"])-1
        trace=xs[-1]["actual_mode_trace"]
        while start and trace[start-1]["mode"]=="GROUND" and trace[start-1]["speed_mps"]<=1e-7 and math.dist([trace[start-1]["pose"][k] for k in ("x","y","z")],[target[k] for k in ("x","y","z")])<=m["config"]["mission"]["delivery_radius_m"]+1e-7:
            start-=1
        check(delivered-trace[start]["sim_time"]>=m["config"]["mission"]["delivery_hold_s"]-1e-7,f"mandatory service {p}")
    transitions=[t for x in xs for t in x["transition_events"]]
    distances=Counter()
    for x in xs:
        tr=x["actual_mode_trace"]
        for a,b in zip(tr,tr[1:]):
            distances[b["mode"]]+=math.dist([a["pose"][k] for k in ("x","y","z")],[b["pose"][k] for k in ("x","y","z")])
    derived=dict(energy_used_j=sum(x["energy_used_j"] for x in xs),hazard_exposure_s=sum(x["hazard_exposure"] for x in xs),
        ground_distance_m=distances["GROUND"],air_distance_m=distances["AIR"],transition_distance_m=distances["TAKEOFF"]+distances["LANDING"],
        transition_attempts=len(transitions),completed_mode_transitions=sum(t["outcome"]=="COMPLETED" for t in transitions),
        rejected_or_failed_transitions=sum(t["outcome"]!="COMPLETED" for t in transitions),execution_failure_count=sum(x["failure_reason"] is not None for x in xs))
    for k,v in derived.items():
        check(close(s[k],v),f"raw resource {p}/{k}")
    if not success:
        if xs and xs[-1]["failure_reason"] is not None:
            reason=xs[-1]["failure_reason"]
            term="DEADLINE_EXPIRED" if reason=="deadline" else "ENERGY_EXHAUSTED" if reason=="energy_reserve_exhausted" else "EXECUTION_FAILURE"
        elif ds[-1]["payload"]["status"]!="ACTION":
            term={"NOT_VIABLE":"NOT_VIABLE","UNKNOWN":"UNKNOWN","STOP":"PLANNER_STOP"}[ds[-1]["payload"]["status"]]
            reason=ds[-1]["payload"]["reason"]
        else:
            term,reason="MACRO_LIMIT","macro_budget"
        check((s["termination"],s["termination_reason"])==(term,reason),f"termination reconstruction {p}")
    forecast={}
    for e in es:
        if e["event_type"]=="forecast_issued":
            key=str(e["sim_time"]);value=e["payload"]["forecast_id"]
            check(key not in forecast or forecast[key]==value,f"inconsistent issue {p}")
            forecast[key]=value
        elif e["event_type"]=="planner_decision":
            d=e["payload"]
            if d["macro"]:
                check(d["macro"]["plan_issue_time"]<=e["sim_time"]+1e-8,f"future issue {p}")
    sims=configuration(method)["simulations"] if "simulations" in configuration(method) else 0
    cap=sum(d["payload"]["reason"]=="planning_wall_time_cap" or (method.startswith("bm_mcts") and
        d["payload"]["diagnostics"]["budget_exhausted"] and d["payload"]["diagnostics"]["simulations"]<sims) for d in ds)
    r=dict(s,phase=c["phase"],suite=c["suite"],instance_id=c["entry"]["instance_id"],base_id=c["base_id"],
        family=c["entry"]["family"],topology=c["entry"]["topology"],scale=c["entry"]["scale"],mission_window=c["entry"]["mission_window"],
        method=method,cap=int(cap>0),cap_calls=cap,unknown=int(s["termination"]=="UNKNOWN"),
        first_plan_cap=ds[0]["payload"]["reason"]=="planning_wall_time_cap",path=str(p),
        deadline_factor=c.get("deadline_factor"),hazard_factor=c.get("hazard_factor"),
        decisions=[d["payload"] for d in ds],decision_times=[d["sim_time"] for d in ds],events_count=len(es))
    if c["phase"]=="7.7":
        r["resources"]=read(p/"resources.json")
        check(len(r["resources"])==len(ds),f"resource counters {p}")
    return r,m,forecast


def raw_audit():
    cells=expected();rows=[];paths=set();regression=Counter(entries=0,matched_public_inputs=0,comparable_decisions=0,equal_decisions=0,wall_interrupted=0)
    common_forecast_intersections=0;seedsets=defaultdict(set);order_consistent=0
    for index,c in enumerate(cells):
        cfg,graph=scenario_for(c);shared=None;forecasts={};by_method={}
        for method in c["methods"]:
            r,m,issued=raw_cell(c,method);rows.append(r);by_method[method]=r;paths.add(Path(r["path"])/"summary.json")
            check(m["config"]==cfg and m["route_graph"]==graph and m["seeds"]==c["entry"]["seeds"],f"public generator {r['path']}")
            values={k:m[k] for k in ("config","route_graph","seeds","deadline_s","backend","metric_schema")}
            check(shared is None or shared==values,f"shared inputs {r['path']}");shared=values
            for stamp,value in issued.items():
                if stamp in forecasts:
                    check(forecasts[stamp]==value,f"cross-method common-time forecast {r['path']}/{stamp}")
                    common_forecast_intersections+=1
                forecasts[stamp]=value
        seedsets[c["phase"]].update(c["entry"]["seeds"].values())
        if c["phase"]=="7.6":
            regression["entries"]+=1
            loaded=[]
            for method in ("thr","thr_v2"):
                with gzip.open(path_for(c,method)/"public_inputs.pkl.gz","rb") as f:
                    calls=pickle.load(f)  # own, local public-only artifacts
                check(len(calls)==by_method[method]["planning_calls"],f"captured public call count {method}")
                check(all(o.forecast.issue_time<=o.sim_time+1e-8 and not hasattr(o,"seeds") for o,g,s in calls),"public observation boundary")
                loaded.append(calls)
            for j,(a,b) in enumerate(zip(*loaded)):
                if a!=b:
                    continue
                regression["matched_public_inputs"]+=1
                decisions=[by_method[m]["decisions"][j] for m in ("thr","thr_v2")]
                if any(d["reason"]=="planning_wall_time_cap" for d in decisions):
                    regression["wall_interrupted"]+=1
                else:
                    regression["comparable_decisions"]+=1
                    check(decisions[0]==decisions[1],"noninterrupted matching input differs")
                    regression["equal_decisions"]+=1
            # File timestamps are only corroborating evidence, not a process trace.
            observed=sorted(c["methods"],key=lambda method:(path_for(c,method)/"manifest.json").stat().st_mtime_ns)
            shift=index%7
            order_consistent+=observed==list(c["methods"][shift:]+c["methods"][:shift])
        if (index+1)%40==0:
            print(f"Raw cells reconciled {len(rows)}/4272",flush=True)
    actual=set(P76.rglob("summary.json"))|set(P77.rglob("summary.json"))
    check(actual==paths,"missing/extra result cell paths")
    check(not seedsets["7.6"]&seedsets["7.7"],"seed namespace overlap")
    keys=[(r["instance_id"],r["method"]) for r in rows];check(len(keys)==len(set(keys)),"duplicate cells")
    for c in cells:
        seedsets["all"].update(c["entry"]["seeds"].values())
    for p,n in ((P76,3360),(P77,912)):
        b,st=read(p/"batch.json"),read(p/"status.json")
        check(b["planned_runs"]==n and st["status"]=="complete" and st["completed_runs"]==n,"batch completeness")
        phase="7.6" if p==P76 else "7.7"
        cs=[c for c in cells if c["phase"]==phase]
        expected_cells=([dict(suite=c["suite"],entry=c["entry"]) for c in cs] if p==P76 else
            [dict(suite=c["suite"],entry=c["entry"],base_id=c["base_id"],deadline_factor=c.get("deadline_factor"),hazard_factor=c.get("hazard_factor")) for c in cs])
        check(b["cells"]==expected_cells and b["repetitions"]==1,"batch matrix/repetitions")
        check(b["configurations"]=={m:configuration(m) for c in cs for m in c["methods"]},"batch configurations")
    save("audited_rows.json",rows)
    save("integrity.json",dict(status="MATCH",runs=len(rows),counts=dict(Counter(r["suite"] for r in rows)),
        events=sum(r["events_count"] for r in rows),runtime_regression=dict(regression),
        common_time_forecast_intersections=common_forecast_intersections,manifest_mtime_rotation_consistent_entries=order_consistent,
        rotation_note="filesystem corroboration, not proof of historical host isolation",fresh_runs=0,new_physics=0,
        mandatory_service_raw_checked=True,all_terminations_resources_reconstructed=True,
        regime_independent_bases=len({r["base_id"] for r in rows if r["suite"]=="regime"}),
        budget_independent_entries=len({r["base_id"] for r in rows if r["suite"]=="budget"})))


def quantile(values,p):
    if not len(values):return None
    x=sorted(values);pos=(len(x)-1)*p;lo=int(pos);hi=math.ceil(pos)
    return float(x[lo]+(x[hi]-x[lo])*(pos-lo))


def describe(values):
    v=list(values)
    return dict(n=len(v),mean=statistics.mean(v) if v else None,sd=statistics.stdev(v) if len(v)>1 else None,
        median=quantile(v,.5),q25=quantile(v,.25),q75=quantile(v,.75),min=min(v) if v else None,max=max(v) if v else None)


def wilson(k,n):
    if not n:return [None,None]
    z=1.959963984540054;p=k/n;d=1+z*z/n
    return [max(0.,(p+z*z/(2*n)-z*math.sqrt(p*(1-p)/n+z*z/(4*n*n)))/d),
            min(1.,(p+z*z/(2*n)+z*math.sqrt(p*(1-p)/n+z*z/(4*n*n)))/d)]


def mcnemar(b,c):
    return min(1.,2*sum(math.comb(b+c,i) for i in range(min(b,c)+1))/2**(b+c)) if b+c else 1.


def holm(ps):
    values={};last=0.
    for i,(k,p) in enumerate(sorted(ps.items(),key=lambda x:x[1])):
        last=max(last,min(1.,(len(ps)-i)*p));values[k]=last
    return values


_weights={}
def bootstrap(pairs,fields,phase,joint=False):
    import numpy as np
    if joint:pairs=[(a,b) for a,b in pairs if a[PRIMARY] and b[PRIMARY]]
    if not pairs:return {f:dict(n=0,mean=None,ci95=[None,None],**({"clusters":0} if phase=="7.7" else {})) for f in fields}
    groups=defaultdict(dict)
    for a,b in pairs:
        group=(FAMILIES.index(a["family"]),TOPOLOGIES.index(a["topology"]),a["scale"]) if phase=="7.6" else (FAMILIES.index(a["family"]),)
        cluster=a["base_id"]
        groups[group].setdefault(cluster,[]).append([a[f]-b[f] for f in fields])
    groups=[list(groups[k].values()) for k in sorted(groups)]
    clusters=[c for g in groups for c in g];sizes=tuple(map(len,groups));seed=7606 if phase=="7.6" else 7707
    key=(seed,sizes)
    if key not in _weights:
        rng=random.Random(seed);weights=np.zeros((10000,sum(sizes)),dtype=np.int16)
        for j in range(10000):
            offset=0
            for length in sizes:
                for _ in range(length):weights[j,offset+rng.randrange(length)]+=1
                offset+=length
        _weights[key]=weights
    sums=np.array([[sum(v[i] for v in c) for i in range(len(fields))] for c in clusters],dtype=float)
    ns=np.array([len(c) for c in clusters],dtype=np.int16)
    weights=_weights[key]
    draws=(weights@sums)/(weights@ns)[:,None]
    ordered=np.sort(draws,axis=0)
    def percentile(p):
        pos=9999*p;lo=int(pos);return ordered[lo]+(ordered[math.ceil(pos)]-ordered[lo])*(pos-lo)
    low,high=percentile(.025),percentile(.975)
    out={}
    for j,f in enumerate(fields):
        value=dict(n=len(pairs),mean=sum(a[f]-b[f] for a,b in pairs)/len(pairs),ci95=[float(low[j]),float(high[j])])
        if phase=="7.7":value["clusters"]=len(clusters)
        out[f]=value
    return out


def contrast(rows,left,right,phase,fields=SECONDARY):
    lookup={(r["instance_id"],r["method"]):r for r in rows}
    ps=[(a,lookup[a["instance_id"],right]) for a in rows if a["method"]==left]
    tab=Counter((a[PRIMARY],b[PRIMARY]) for a,b in ps)
    ci=bootstrap(ps,(PRIMARY,"cap","unknown")+fields,phase)
    return dict(left=left,right=right,n=len(ps),both_success=tab[True,True],left_only_success=tab[True,False],
        right_only_success=tab[False,True],neither_success=tab[False,False],success_difference=ci.pop(PRIMARY),
        secondary=ci,joint_success_delivery=bootstrap(ps,("delivery_time_s","lateness_s"),phase,joint=True),
        p_exact=mcnemar(tab[True,False],tab[False,True]) if phase=="7.6" else None)


def audit_statistics():
    rows=read(OUT/"audited_rows.json");a76=read(P76/"analysis.json");a77=read(P77/"analysis.json")
    mismatches=[];checked=[]
    def compare(actual,expected,label):
        if isinstance(expected,dict):
            for k,v in expected.items():
                check(k in actual,f"missing independently derived field {label}/{k}")
                compare(actual[k],v,label+"/"+k)
        elif isinstance(expected,list):
            check(len(actual)==len(expected),f"length {label}")
            for i,(a,b) in enumerate(zip(actual,expected)):compare(a,b,f"{label}/{i}")
        else:
            ok=close(actual,expected) if isinstance(expected,float) and isinstance(actual,(float,int)) else actual==expected
            checked.append(label)
            if not ok:mismatches.append(dict(field=label,independent=actual,original=expected))
    output={"7.6":{},"7.7":{}}
    for suite in ("nominal","stress"):
        pool=[r for r in rows if r["suite"]==suite]
        summaries={}
        for method in METHODS:
            rs=[r for r in pool if r["method"]==method];original=a76["overall"][suite][method]
            succ=sum(r[PRIMARY] for r in rs);lat=[t for r in rs for t in r["planning_latency_ms"]]
            work=[w for r in rs for w in r["planning_work"] if w is not None]
            summary=dict(n=len(rs),successes=succ,success_estimate=succ/len(rs),success_ci95=wilson(succ,len(rs)),
                terminations={t:sum(r["termination"]==t for r in rs) for t in TERMS},reasons=dict(Counter(r["termination_reason"] for r in rs)),
                secondary={f:describe(r[f] for r in rs) for f in SECONDARY},
                delivery_success_conditioned={f:describe(r[f] for r in rs if r[PRIMARY]) for f in ("delivery_time_s","lateness_s")},
                planning_latency_per_call_ms=dict(describe(lat),p90=quantile(lat,.9)),
                search_work={f:describe(w[f] for w in work if w[f] is not None) for f in ("expanded_states","simulations","rollout_steps","unique_mode_sequences")},
                null_expanded_counters=sum(w is None or w["expanded_states"] is None for r in rs for w in r["planning_work"]),
                cap_calls=sum(r["cap_calls"] for r in rs),mcts_completed_256_calls=sum(w["simulations"]==256 for w in work),
                wall_cap_unknowns=sum(r["termination_reason"]=="planning_wall_time_cap" for r in rs),
                budget_exhausted_calls=sum(w["budget_exhausted"] for w in work))
            for f in ("planning_latency_total_ms","planning_latency_max_ms"):summary["secondary"][f]["p90"]=quantile([r[f] for r in rs],.9)
            for name,field in (("episode_cap","cap"),("unknown","unknown"),("first_plan_cap","first_plan_cap")):
                count=sum(r[field] for r in rs)
                summary[name]=dict(count=count,n=len(rs),estimate=count/len(rs),ci95=wilson(count,len(rs)))
            compare(summary,original,f"7.6/{suite}/{method}");summaries[method]=summary
        cs={m:contrast(pool,"thr_v2",m,"7.6") for m in METHODS if m!="thr_v2"}
        adjusted=holm({m:cs[m]["p_exact"] for m in ("forward","thr","thr_ground")}) if suite=="nominal" else {}
        for m,c in cs.items():
            c.update(inferential=m in adjusted,p_holm=adjusted.get(m))
            if m not in adjusted:c["p_exact"]=None
            saved=a76["comparisons"][suite][m]
            # Separately audit original two-test compute family, without adding tests.
            for field in ("cap","unknown"):
                lp={r["instance_id"]:r for r in pool if r["method"]=="thr_v2"}
                rp={r["instance_id"]:r for r in pool if r["method"]==m}
                b=sum(lp[k][field]>rp[k][field] for k in lp);cc=sum(lp[k][field]<rp[k][field] for k in lp)
                c[field+"_comparison"]=dict(v2_only=b,other_only=cc,p_exact=mcnemar(b,cc))
            compare(c,saved,f"7.6/{suite}/contrast/{m}")
        output["7.6"][suite]=dict(overall=summaries,comparisons=cs)
        forward=contrast(pool,"forward","static","7.6",fields=())
        fwd={r["instance_id"]:r for r in pool if r["method"]=="forward"}
        sta={r["instance_id"]:r for r in pool if r["method"]=="static"}
        for field in ("cap","unknown"):
            b=sum(fwd[k][field]>sta[k][field] for k in fwd);cc=sum(fwd[k][field]<sta[k][field] for k in fwd)
            forward[field+"_comparison"]=dict(v2_only=b,other_only=cc,p_exact=mcnemar(b,cc))
        compare(forward,a76["static_to_forward"][suite],f"7.6/{suite}/static_to_forward")
        output["7.6"][suite]["static_to_forward"]=forward
    compute={name:dict(output["7.6"]["stress"]["comparisons"]["thr"][field+"_comparison"])
        for name,field in (("episode_cap","cap"),("unknown","unknown"))}
    ps=holm({k:v["p_exact"] for k,v in compute.items()})
    for k,v in compute.items():v["p_holm"]=ps[k]
    compare(compute,a76["stress_compute_tests"],"7.6/stress_compute")
    output["7.6"]["stress_compute_tests"]=compute
    for suite,methods in (("budget",BM),("regime",RM)):
        pool=[r for r in rows if r["suite"]==suite]
        sums={}
        for method in methods:
            rs=[r for r in pool if r["method"]==method];succ=sum(r[PRIMARY] for r in rs)
            ci=wilson(succ,len(rs)) if suite=="budget" else bootstrap([(r,dict(r,**{PRIMARY:0})) for r in rs],(PRIMARY,),"7.7")[PRIMARY]["ci95"]
            sums[method]=dict(n=len(rs),successes=succ,success_ci95=ci,independent_bases=len({r["base_id"] for r in rs}))
            compare(sums[method],{k:a77[suite][method][k] for k in sums[method]},f"7.7/{suite}/{method}")
        cs=[]
        for saved in a77[suite+"_comparisons"]:
            cc=contrast(pool,saved["left"],saved["right"],"7.7")
            # Do not expose newly computed p-values for descriptive comparisons.
            cc.pop("p_exact")
            derived=dict(left=cc["left"],right=cc["right"],pairs=cc["n"],success_difference=cc["success_difference"],
                left_only=cc["left_only_success"],right_only=cc["right_only_success"],joint_success_n=cc["both_success"],
                joint_success_delivery=cc["joint_success_delivery"]["delivery_time_s"],
                secondary={k:v for k,v in cc["secondary"].items() if k in SECONDARY})
            compare(derived,saved,f"7.7/{suite}/contrast/{saved['left']}-{saved['right']}");cs.append(derived)
        output["7.7"][suite]=dict(overall=sums,comparisons=cs)
    for cell,values in a77["regime_cells"].items():
        d,h=cell.split("-h");d=float(d[1:]);h=float(h)
        pool=[r for r in rows if r["suite"]=="regime" and r["deadline_factor"]==d and r["hazard_factor"]==h]
        for m in RM:
            rs=[r for r in pool if r["method"]==m];k=sum(r[PRIMARY] for r in rs)
            compare([k,len(rs),wilson(k,len(rs))],[values["methods"][m]["successes"],values["methods"][m]["n"],values["methods"][m]["success_ci95"]],f"7.7/{cell}/{m}")
        for saved in values["comparisons"]:
            cc=contrast(pool,saved["left"],saved["right"],"7.7");cc.pop("p_exact")
            derived=dict(left=cc["left"],right=cc["right"],pairs=cc["n"],success_difference=cc["success_difference"],
                left_only=cc["left_only_success"],right_only=cc["right_only_success"],joint_success_n=cc["both_success"],
                joint_success_delivery=cc["joint_success_delivery"]["delivery_time_s"],secondary={k:v for k,v in cc["secondary"].items() if k in SECONDARY})
            compare(derived,saved,f"7.7/{cell}/contrast/{saved['right']}")
    save("statistics.json",dict(status="MATCH" if not mismatches else "DISCREPANCY",independent_scalar_checks=len(checked),
        mismatches=mismatches,results=output,bootstrap_seeds=dict(phase76=7606,phase77=7707),bootstrap_draws=10000,
        note="Independent code; NumPy evaluates sums of the same Python-Random matched/cluster draws; no analysis writers/loaders called"))
    print(f"Independent scalar checks {len(checked)}, discrepancies {len(mismatches)}",flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("section",choices=("raw","statistics"));a=parser.parse_args()
    check(os.environ.get("HYBRID_STANDARD_IMAGE")==IMAGE,"Use standard offline Docker")
    def prohibited(*args,**kwargs):raise RuntimeError("Audit prohibits planner performance, backend creation and subprocesses")
    with ExitStack() as stack:
        for target in ("subprocess.Popen","os.system","hybrid_benchmark.benchmark_runner._run_episode",
            "hybrid_benchmark._runtime.backend.FastBackend.__init__","planners.thr.planner.HybridPlanner.plan",
            "planners.thr_v2.planner.THRV2Planner.plan","planners.bm_mcts.BimodalMCTS.decide"):
            stack.enter_context(patch(target,prohibited))
        (raw_audit if a.section=="raw" else audit_statistics)()


if __name__=="__main__":main()
