"""Standalone SVGs and paper-facing descriptive tables from retained evidence."""
from collections import Counter
import html
import json
import math
from .logging import output_path
from .phase7_7_sets import ROOT, BUDGET_METHODS, REGIME_METHODS, STATES, SIMULATIONS, DEADLINES, HAZARDS
from .phase6_statistics import SECONDARY
from .phase7_7_statistics import load_complete, semantics, summarize, comparison


def write(path, body):
    with path.open("x") as stream:
        stream.write(body)


def text(x,y,value,size=13,color="#263238"):
    return f'<text x="{x}" y="{y}" font-family="sans-serif" font-size="{size}" fill="{color}">{html.escape(str(value))}</text>'


def svg(body,width,height,title):
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}"><title>{html.escape(title)}</title><rect width="100%" height="100%" fill="white"/>{body}</svg>\n'


def curves(a):
    body = text(20,28,"Fresh exploratory resource curves; n=32 matched environments per level",18)
    for col,(name,levels,prefix,color) in enumerate((("THR-v2 states",STATES,"thr_v2_s","#00695c"),
                                                   ("BM-MCTS simulations",SIMULATIONS,"bm_mcts_n","#9c4770"))):
        x0 = 65+col*480
        body += text(x0,60,name,16)
        for tick in (0,.25,.5,.75,1):
            y = 280-180*tick
            body += f'<path d="M{x0},{y}h360" stroke="#ddd"/>'+text(x0-40,y+4,f"{tick:.0%}",11)
        points=[]
        for i,level in enumerate(levels):
            x=x0+40+280*(math.log(level)-math.log(levels[0]))/(math.log(levels[-1])-math.log(levels[0]))
            v=a["budget"][prefix+str(level)]
            p=v["success_estimate"]
            lo,hi=v["success_ci95"]
            y=280-180*p
            points.append(f"{x},{y}")
            body += f'<path d="M{x},{280-180*hi}V{280-180*lo}" stroke="{color}" stroke-width="2"/>'
            body += f'<circle cx="{x}" cy="{y}" r="5" fill="{color}"/>'
            body += text(x-25,300,level)+text(x-30,y-12,f"{v['successes']}/32",12,color)
            body += text(x-55,330,f"UNKNOWN {v['unknown']['count']}/32",11)
            body += text(x-60,352,f"cap {v['cap_episodes']['count']}/32",11)
            lat=v["planning_latency_per_call_ms"]
            body += text(x-65,386,f"p50 {lat['median']:.1f} ms",11)+text(x-65,405,f"p90 {lat['p90']:.1f} ms",11)
            body += text(x-65,424,f"max {lat['max']:.1f} ms",11)
        body += f'<polyline points="{" ".join(points)}" fill="none" stroke="{color}" stroke-width="2"/>'
    body+=text(20,461,"Log budget axis; pointwise Wilson 95% CI. Matched entries; no default-budget adoption.",12)
    return svg(body,980,485,"Compute budget to success, UNKNOWN, wall cap and measured latency")


def regime_map(a):
    body=text(20,28,"Deadline × hazard map — delivery success /16 per cell",18)
    body+=text(20,49,"16 independent bases reused across all nine conditions; fresh descriptive evidence",12)
    for index,method in enumerate(REGIME_METHODS):
        x0=45+(index%3)*310
        y0=100+(index//3)*275
        body+=text(x0,y0-18,method,15)
        for j,h in enumerate(HAZARDS):
            body+=text(x0+75*j+7,y0+12,f"h={h}",11)
        for i,d in enumerate(DEADLINES):
            body+=text(x0-35,y0+48+57*i,f"{d}×",11)
            for j,h in enumerate(HAZARDS):
                v=a["regime_cells"][f"d{d}-h{h}"]["methods"][method]
                shade=round(245-120*v["success_estimate"])
                color=f"rgb({shade},{min(250,shade+30)},{min(250,shade+20)})"
                x,y=x0+75*j,y0+24+57*i
                body+=f'<rect x="{x}" y="{y}" width="70" height="52" fill="{color}" stroke="#eee"/>'
                body+=text(x+12,y+23,f"{v['successes']}/16",14)
                body+=text(x+8,y+41,f"AIR {v['air_use']['count']}",10)
        body+=text(x0,y0+214,"Rows: deadline / physics-only Tmin",10)
    body+=text(20,655,"Cols: hazard speed. AIR count means nonzero AIR distance; energy/transitions/CIs in tables.json and report.md.",11)
    return svg(body,980,680,"Method-independent deadline hazard delivery and cross-modal regime map")


def main():
    root=output_path(ROOT)
    a=json.loads((root / "analysis.json").read_text())
    cert=json.loads((root / "certificates.json").read_text())
    rows=load_complete()
    write(root / "budget-curves.svg",curves(a))
    write(root / "regime-map.svg",regime_map(a))
    lines=["# Phase 7.7 descriptive mechanism/resource evidence", "",
        "912 fresh runs: 192 budget +720 regime; 32 independent budget entries,16 regime bases.",
        "No confirmatory tests or default-budget change. Phase 7.6 conclusions remain frozen.","",
        "| Budget variant | Success (Wilson 95%) | First / any solution | NOT_VIABLE | UNKNOWN | Cap episodes/calls | p50/p90/max ms | Mean episode total ms |",
        "|---|---|---:|---:|---:|---:|---|---:|"]
    for m in BUDGET_METHODS:
        v=a["budget"][m];lat=v["planning_latency_per_call_ms"]
        lo,hi=v["success_ci95"]
        lines.append(f"| {m} | {v['successes']}/32 [{lo:.1%},{hi:.1%}] | {v['first_solution']['count']}/{v['any_solution']['count']} | "
            f"{v['terminations']['NOT_VIABLE']} | {v['unknown']['count']} | {v['cap_episodes']['count']}/{v['cap_calls']} | "
            f"{lat['median']:.1f}/{lat['p90']:.1f}/{lat['max']:.1f} | {v['secondary']['planning_latency_total_ms']['mean']:.1f} |")
    lines += ["", "| Variant | Expanded mean/max | Simulations mean/max | Rollout steps mean/max | Calls | Episode total p90/max ms |", "|---|---|---|---|---:|---|"]
    for m in BUDGET_METHODS:
        v=a["budget"][m];w=v["search_work"];tot=v["secondary"]["planning_latency_total_ms"]
        lines.append(f"| {m} | "+" | ".join(f"{w[f]['mean']:.1f}/{w[f]['max']}" for f in ("expanded_states","simulations","rollout_steps"))+
            f" | {v['planning_latency_per_call_ms']['n']} | {tot['p90']:.1f}/{tot['max']:.1f} |")
    lines += ["", "| THR state limit | Expanded unique states p50/p90/max | Utilization p50/p90/max | Cache shallow bytes max | Latency/slack p90 | Latency/executed macro p90 |", "|---|---|---|---:|---:|---:|"]
    for n in STATES:
        v=a["budget"][f"thr_v2_s{n}"];s=v["resource_observations"]["unique_bellman_states_reported"];u=v["state_budget_utilization"]
        lines.append(f"| {n} | {s['median']:.0f}/{s['p90']:.0f}/{s['max']:.0f} | {u['median']:.3f}/{u['p90']:.3f}/{u['max']:.3f} | "
            f"{v['resource_observations']['shallow_cache_bytes']['max']:.0f} | {v['latency_to_slack']['p90']:.2%} | {v['latency_to_macro']['p90']:.2%} |")
    lines += ["", "Shallow cache bytes exclude nested payload, Bellman memo and total RSS; saturated states are reported cap counts.",
              "Planning freezes simulator time; real robot compute consumes mission time. Failed delivery times stay null.","",
              "| Low → high state budget | Low state UNKNOWN n | Matched episode destinations | Same original public-input decisions |","|---|---:|---|---|"]
    for v in a["state_migrations"]:
        cuts=Counter(c["higher_decision_at_unknown_input"]["status"] if c["higher_decision_at_unknown_input"]
                     else "public_input_not_observed" for c in v["cases"])
        lines.append(f"| {v['low']} → {v['high']} | {v['n']} | {v['destinations']} | {dict(cuts)} |")
    lines += ["", "| Budget matched contrast | Success difference pp [pointwise95%] | Left-only / right-only | Joint-success n | Joint delivery Δs [95%] |", "|---|---|---:|---:|---|"]
    for v in a["budget_comparisons"]:
        d=v["success_difference"];dt=v["joint_success_delivery"]
        rendered="null" if dt["mean"] is None else f"{dt['mean']:.3f} [{dt['ci95'][0]:.3f},{dt['ci95'][1]:.3f}]"
        lines.append(f"| {v['left']} − {v['right']} | {100*d['mean']:.2f} [{100*d['ci95'][0]:.2f},{100*d['ci95'][1]:.2f}] | {v['left_only']}/{v['right_only']} | {v['joint_success_n']} | {rendered} |")
    lines += ["", "| Deadline factor | Hazard speed | " + " | ".join(REGIME_METHODS)+" |", "|---|---|"+"---:|"*len(REGIME_METHODS)]
    for d in DEADLINES:
        for h in HAZARDS:
            ms=a["regime_cells"][f"d{d}-h{h}"]["methods"]
            lines.append(f"| {d} | {h} | "+" | ".join(f"{ms[m]['successes']}/16" for m in REGIME_METHODS)+" |")
    lines += ["", "Regime aggregate conditions are correlated: success95% intervals below resample16 base clusters, never n144 independent.", "",
              "| Regime method | Success /144 [cluster95%] | Mean Ground/Air m | Mean transitions | Mean energy J | p50/p90/max ms |","|---|---|---|---:|---:|---|"]
    for m,v in a["regime"].items():
        lo,hi=v["success_ci95"];s=v["secondary"];lat=v["planning_latency_per_call_ms"]
        lines.append(f"| {m} | {v['successes']}/144 [{lo:.1%},{hi:.1%}] | {s['ground_distance_m']['mean']:.2f}/{s['air_distance_m']['mean']:.2f} | "
            f"{s['completed_mode_transitions']['mean']:.2f} | {s['energy_used_j']['mean']:.1f} | {lat['median']:.1f}/{lat['p90']:.1f}/{lat['max']:.1f} |")
    lines += ["", "| Regime matched contrast | Success Δ pp [cluster95%] | Left-only/right-only | Joint-success n | Joint delivery Δs [95%] |", "|---|---|---:|---:|---|"]
    for v in a["regime_comparisons"]:
        d=v["success_difference"];dt=v["joint_success_delivery"]
        rendered="null" if dt["mean"] is None else f"{dt['mean']:.3f} [{dt['ci95'][0]:.3f},{dt['ci95'][1]:.3f}]"
        lines.append(f"| {v['left']} − {v['right']} | {100*d['mean']:.2f} [{100*d['ci95'][0]:.2f},{100*d['ci95'][1]:.2f}] | {v['left_only']}/{v['right_only']} | {v['joint_success_n']} | {rendered} |")
    mandatory=("DELIVERY_SUCCESS","CERTIFIED_NOT_VIABLE","STATE_LIMIT_UNKNOWN","HORIZON_UNKNOWN",
               "WALL_TIME_UNKNOWN","WITNESS_RUNTIME_FAILURE","NO_COMPLETE_SEQUENCE_SAMPLED_UNKNOWN","RUNTIME_FAILURE")
    categories=sorted(set(mandatory) | {k for section in (a["budget"],a["regime"]) for m,v in section.items() for k in v["semantic_categories"]})
    for suite in ("budget","regime"):
        lines += ["", f"Default-budget semantic table — {suite}", "",
                  "| Semantic outcome | THR-v2 3000 | BM-MCTS 256 |", "|---|---:|---:|"]
        for category in mandatory:
            lines.append(f"| {category} | "+" | ".join(f"{a[suite][m]['semantic_categories'].get(category,0)} "
                f"({a[suite][m]['semantic_rates'].get(category,0):.1%})" for m in ("thr_v2_s3000","bm_mcts_n256"))+" |")
        lines += ["", "| Method | First / any solution episodes | Witness / complete-sequence ACTION calls | Total calls | Cap episodes/calls |",
                  "|---|---:|---:|---:|---:|"]
        for m in ("thr_v2_s3000","bm_mcts_n256"):
            v=a[suite][m]
            lines.append(f"| {m} | {v['first_solution']['count']}/{v['any_solution']['count']} | "
                f"{v['decision_counts'].get('ACTION',0)} | {v['planning_latency_per_call_ms']['n']} | {v['cap_episodes']['count']}/{v['cap_calls']} |")
    lines += ["", "Paper-facing certificate/failure semantics — columns are fresh runs, not independent decisions.","",
              "| Suite / variant | " + " | ".join(categories)+" |", "|---|"+"---:|"*len(categories)]
    for suite in ("budget","regime"):
        for m,v in a[suite].items():
            lines.append(f"| {suite}/{m} | "+" | ".join(f"{v['semantic_categories'].get(c,0)} ({v['semantic_rates'].get(c,0):.1%})" for c in categories)+" |")
    lines += ["", "THR NOT_VIABLE is local finite-graph/forecast certification; MCTS no-complete sampling UNKNOWN proves no infeasibility.",
              "VIABLE/complete-sequence availability is distinct from successful stochastic execution.","",
              "| NOT_VIABLE cause | Budget terminations | Regime terminations |","|---|---:|---:|"]
    cause_categories=("static_graph_legal_site_connectivity","deadline_service","ground_hazard","air_move_hazard",
        "transition_window","battery_reserve","multiple_constraints_jointly_binding",
        "multiple_alternative_binding_causes","diagnostic_unresolved")
    for cause in cause_categories:
        lines.append(f"| {cause} | "+" | ".join(str(sum(c["suite"]==s and c["cause"]==cause for c in cert["cases"])) for s in ("budget","regime"))+" |")
    lines += ["", "Counts across budgets/conditions reuse base cases; relaxation is explanation only, never executable success evidence.",
              "Full family/topology/regime distributions and every diagnostic query are retained in certificates.json.","",
              "Representative semantic cases, deterministic first entry ID in each category:", ""]
    for suite in ("budget","regime"):
        for method in ("thr_v2_s3000","bm_mcts_n256"):
            selected=sorted((r for r in rows if r["suite"]==suite and r["method"]==method),key=lambda r:r["instance_id"])
            for category in sorted({semantics(r) for r in selected}):
                r=next(r for r in selected if semantics(r)==category)
                lines.append(f"- {suite}/{method}: {category}; {r['instance_id']}; {r['termination_reason']}.")
    lines += ["", "| All-run mean secondary | " + " | ".join(REGIME_METHODS)+" |", "|---|"+"---:|"*len(REGIME_METHODS)]
    for f in SECONDARY:
        lines.append(f"| {f} | "+" | ".join(f"{a['regime'][m]['secondary'][f]['mean']:.3f}" for m in REGIME_METHODS)+" |")
    lines += ["", "Primary success accompanies all efficiency descriptions; early failure can reduce apparent resource totals.",
              "Joint-success delivery excludes failed/censored pairs. All cell95% success CIs and secondary paired intervals: analysis.json.",
              "Ground-only keeps its original v1 computational implementation; latency comparison has this asymmetry.","",
              "State-space gate: "+json.dumps(a["state_space_gate"],ensure_ascii=False), ""]
    write(root / "report.md","\n".join(lines))
    # Stratified certificate causes and representative inputs for paper tables.
    cause_tables={suite:{field:{str(value):dict(Counter(c["cause"] for c in cert["cases"] if c["suite"]==suite and c[field]==value))
        for value in sorted({c[field] for c in cert["cases"] if c["suite"]==suite})}
        for field in ("family","topology","scale","method","deadline_factor","hazard_factor")}
        for suite in ("budget","regime")}
    cause_tables["regime"]["regime_cells"]={f"d{d}-h{h}":dict(Counter(c["cause"] for c in cert["cases"] if
        c["suite"]=="regime" and c["deadline_factor"]==d and c["hazard_factor"]==h)) for d in DEADLINES for h in HAZARDS}
    regime_rows=[r for r in rows if r["suite"]=="regime"]
    marginal={field:{str(level):dict(methods={m:summarize([r for r in regime_rows if r[field]==level and r["method"]==m])
        for m in REGIME_METHODS},comparisons=[comparison([r for r in regime_rows if r[field]==level],"thr_v2_s3000",m)
        for m in REGIME_METHODS if m!="thr_v2_s3000"])
        for level in levels} for field,levels in (("deadline_factor",DEADLINES),("hazard_factor",HAZARDS))}
    representative={cause:next(c for c in sorted(cert["cases"],key=lambda c:(c["instance_id"],c["method"])) if c["cause"]==cause)
                    for cause in sorted({c["cause"] for c in cert["cases"]})}
    write(root / "tables.json",json.dumps(dict(cause_tables=cause_tables,representative_certificate_cases=representative,
          regime_marginals=marginal),
          ensure_ascii=False,indent=2,allow_nan=False)+"\n")
    print(root / "report.md")


if __name__ == "__main__":
    main()
