"""Independent export reconciliation, adverse-case decomposition and presentation.

Reads Codex3's raw-derived results. Never calls the Codex1 extraction pipeline,
experiment runners, a planner, a backend or physics. Original tables are preserved.
"""
import argparse
from collections import Counter,defaultdict
import csv
import difflib
import json
import math
import os
from pathlib import Path
import platform
import shutil
import sys
from .phase8b_codex3_audit import (OUT,P76,P77,C1,PRIMARY,METHODS,BM,RM,SECONDARY,TERMS,IMAGE,
    read,save,csv_save,check,close,expected,configuration,path_for,describe,quantile,wilson)


def parsed(s):
    if s=="":return None
    if s in ("True","False"):return s=="True"
    try:return json.loads(s)
    except (ValueError,TypeError):return s


def equal(a,b):
    if isinstance(b,dict):return isinstance(a,dict) and a.keys()==b.keys() and all(equal(a[k],v) for k,v in b.items())
    if isinstance(b,(list,tuple)):return isinstance(a,(list,tuple)) and len(a)==len(b) and all(equal(x,y) for x,y in zip(a,b))
    if isinstance(b,float):return isinstance(a,(int,float)) and close(a,b)
    return a==b


def export_audit():
    rows=read(OUT/"audited_rows.json");stats=read(OUT/"statistics.json")
    check(stats["status"]=="MATCH","Resolve independent statistical discrepancies first")
    p=stats["results"]["7.6"];q=stats["results"]["7.7"]
    all_tables=[];problems=[]
    for path in sorted(C1.glob("table_*.csv")):
        table=path.stem.removeprefix("table_");records=list(csv.DictReader(path.open()));fields_checked=0
        for j,raw in enumerate(records):
            r={k:parsed(v) for k,v in raw.items()};s=r.get("stratum");m=r.get("method");wanted={}
            if table=="success":
                v=p[s]["overall"][m];wanted=dict(n=v["n"],successes=v["successes"],rate=v["success_estimate"],ci95_low=v["success_ci95"][0],ci95_high=v["success_ci95"][1])
            elif table=="compute":
                v=p[s]["overall"][m];d=v["planning_latency_per_call_ms"]
                wanted=dict(n=v["n"],calls=d["n"],call_p50_ms=d["median"],call_p90_ms=d["p90"],call_max_ms=d["max"],
                    cap_calls=v["cap_calls"],cap_episodes=v["episode_cap"]["count"],first_caps=v["first_plan_cap"]["count"],
                    unknown=v["unknown"]["count"],termination_reasons=v["reasons"],null_counters=v["null_expanded_counters"],
                    mcts_complete_256_calls=v["mcts_completed_256_calls"],search_work=v["search_work"])
                for f in ("planning_latency_total_ms","planning_latency_max_ms"):
                    for k in ("mean","median","p90","max"):wanted[f"episode_{f}_{k}"]=v["secondary"][f][k]
            elif table=="termination":
                v=p[s]["overall"][m];wanted=dict(n=v["n"],count=v["terminations"][r["termination"]])
            elif table=="paired":
                v=p[s]["comparisons"][r["right"]];d=v["success_difference"]
                wanted=dict(left="thr_v2",n=v["n"],both=v["both_success"],left_only=v["left_only_success"],right_only=v["right_only_success"],
                    neither=v["neither_success"],difference=d["mean"],ci95_low=d["ci95"][0],ci95_high=d["ci95"][1],
                    inferential=v["inferential"],p_exact=v["p_exact"],p_holm=v["p_holm"],joint_success_delivery=v["joint_success_delivery"],secondary_paired=v["secondary"])
            elif table=="secondary":
                v=p[s]["overall"][m]
                wanted=v["secondary" if r["population"]=="all_runs" else "delivery_success_conditioned"][r["metric"]]
            elif table=="subgroups":
                rs=[x for x in rows if x["suite"]==s and x["method"]==m and str(x[r["axis"]])==str(r["value"])];k=sum(x[PRIMARY] for x in rs)
                wanted=dict(n=len(rs),successes=k,ci95=wilson(k,len(rs)),cap_episodes=sum(x["cap"] for x in rs),unknown=sum(x["unknown"] for x in rs))
            elif table=="ablation":
                key=r["mechanism"]
                v=p[s]["static_to_forward"] if key.startswith("arrival_time") else p[s]["comparisons"]["forward" if key.startswith("deadline") else "thr" if key.startswith("implementation") else "thr_ground"]
                wanted=dict(n=v["n"],left_only=v["left_only_success"],right_only=v["right_only_success"],difference=v["success_difference"])
            elif table=="mechanism":
                suite=r["suite"];rs=[x for x in rows if x["suite"]==suite and x["method"]==m];v=q[suite]["overall"][m]
                lat=[t for x in rs for t in x["planning_latency_ms"]]
                wanted=dict(n_conditions=len(rs),independent_bases=v["independent_bases"],successes=v["successes"],ci95=v["success_ci95"],
                    ci_method="Wilson" if suite=="budget" else "family-stratified base-cluster bootstrap",
                    latency=dict(describe(lat),p90=quantile(lat,.9)),episode_total=dict(describe(x["planning_latency_total_ms"] for x in rs),p90=quantile([x["planning_latency_total_ms"] for x in rs],.9)),
                    semantic_categories=dict(Counter(semantic(x) for x in rs)),classification="exploratory_descriptive_only")
            elif table=="mechanism_paired":
                v=next(x for x in q[r["suite"]]["comparisons"] if x["left"]==r["left"] and x["right"]==r["right"])
                wanted={k:v[k] for k in r if k!="suite"}
            elif table=="regime":
                d,h=r["cell"].split("-h");d=float(d[1:]);h=float(h)
                rs=[x for x in rows if x["suite"]=="regime" and x["method"]==m and x["deadline_factor"]==d and x["hazard_factor"]==h];k=sum(x[PRIMARY] for x in rs)
                wanted=dict(n_conditions=len(rs),successes=k,independent_bases=len({x["base_id"] for x in rs}),ci95=wilson(k,len(rs)),classification="exploratory")
            else:raise ValueError("Unexpected publication table")
            for key,value in wanted.items():
                fields_checked+=1
                if not equal(r.get(key),value):problems.append(dict(file=path.name,row=j,field=key,independent=value,export=r.get(key)))
        all_tables.append(dict(file=path.name,rows=len(records),fields_checked=fields_checked,status="MATCH" if not any(x["file"]==path.name for x in problems) else "DISCREPANCY"))
    check(len(all_tables)==10,"All ten CSV tables must be checked")
    # Complete cell exports are independently joined to raw entry/method keys.
    for name,phase in (("confirmatory_cells.csv","7.6"),("exploratory_cells.csv","7.7")):
        records=list(csv.DictReader((C1/name).open()));lookup={(r["instance_id"],r["method"]):r for r in rows if r["phase"]==phase};seen=set()
        for raw in records:
            r={k:parsed(v) for k,v in raw.items()};key=(r["instance_id"],r["method"])
            check(key not in seen and key in lookup,"Cell export duplicate/extra");seen.add(key)
            for field,v in r.items():
                if field=="path":
                    check(str(v).removeprefix("/workspace/")==str(lookup[key][field]).removeprefix("/workspace/"),f"cell export path mismatch {name}/{key}")
                elif field in lookup[key]:check(equal(v,lookup[key][field]),f"cell export mismatch {name}/{key}/{field}")
        check(seen==set(lookup),"Cell export missing rows")
    cells=expected()
    for p,phase in ((P76,"7.6"),(P77,"7.7")):
        b=read(p/"batch.json");cs=[c for c in cells if c["phase"]==phase]
        wanted=([dict(suite=c["suite"],entry=c["entry"]) for c in cs] if p==P76 else
            [dict(suite=c["suite"],entry=c["entry"],base_id=c["base_id"],deadline_factor=c.get("deadline_factor"),hazard_factor=c.get("hazard_factor")) for c in cs])
        check(b["cells"]==wanted and b["repetitions"]==1,"Independent batch registry reconciliation")
        check(b["configurations"]=={m:configuration(m) for c in cs for m in c["methods"]},"Batch frozen configs")
        for c in cs:
            for method in c["methods"]:
                m=read(path_for(c,method)/"manifest.json")
                purpose=f"phase7_6_{c['suite']}_confirmatory" if phase=="7.6" else f"phase7_7_{c['suite']}_descriptive"
                check(m["purpose"]==purpose and m["config_version"]=="dynamic-hybrid-rescue-v2","scope/version metadata")
    save("export_checks.json",dict(status="MATCH" if not problems else "DISCREPANCY",tables=all_tables,problems=problems,
        cell_exports_checked=4272,batch_registry_config_purpose_checks="MATCH",no_new_tests=True))
    if problems:print(json.dumps(problems[:3]),flush=True)
    print("CSV export reconciliation complete",flush=True)


def semantic(row):
    reason,term=row["termination_reason"],row["termination"]
    if term=="DELIVERY_SUCCESS":return term
    if reason in ("planning_wall_time_cap","mcts_wall_time_cap"):return "WALL_TIME_UNKNOWN"
    if term=="NOT_VIABLE":return "CERTIFIED_NOT_VIABLE" if row["method"].startswith("thr_v2") else term
    if reason=="state_limit_reached":return "STATE_LIMIT_UNKNOWN"
    if reason=="forecast_horizon_insufficient":return "HORIZON_UNKNOWN"
    if reason=="no_complete_sequence_sampled":return "NO_COMPLETE_SEQUENCE_SAMPLED_UNKNOWN"
    if term in ("EXECUTION_FAILURE","DEADLINE_EXPIRED","ENERGY_EXHAUSTED"):
        return "WITNESS_RUNTIME_FAILURE" if row["method"].startswith("thr_v2") and any(d["status"]=="ACTION" for d in row["decisions"]) else "RUNTIME_FAILURE"
    return term


def diagnostic_tables():
    rows=read(OUT/"audited_rows.json");cases=[];ablation=[];groups=[]
    for suite in ("nominal","stress"):
        pool=[r for r in rows if r["suite"]==suite];lookup={(r["instance_id"],r["method"]):r for r in pool}
        for v in [r for r in pool if r["method"]=="thr_v2"]:
            m=lookup[v["instance_id"],"bm_mcts"]
            if v[PRIMARY]!=m[PRIMARY]:
                cases.append(dict(suite=suite,instance_id=v["instance_id"],family=v["family"],topology=v["topology"],scale=v["scale"],mission_window=v["mission_window"],
                    winner="thr_v2" if v[PRIMARY] else "bm_mcts",v2_termination=v["termination"],v2_reason=v["termination_reason"],mcts_termination=m["termination"],mcts_reason=m["termination_reason"],
                    v2_first_reason=v["decisions"][0]["reason"],mcts_first_reason=m["decisions"][0]["reason"],
                    v2_first_expanded=v["planning_work"][0]["expanded_states"],mcts_simulations=[w["simulations"] for w in m["planning_work"]],
                    v2_episode_planning_ms=v["planning_latency_total_ms"],mcts_episode_planning_ms=m["planning_latency_total_ms"]))
        for axis in ("family","topology","scale","mission_window"):
            for value in sorted({r[axis] for r in pool}):
                a=[r for r in pool if r["method"]=="thr_v2" and r[axis]==value]
                bs=[lookup[r["instance_id"],"bm_mcts"] for r in a]
                sub=[c for c in cases if c["suite"]==suite and c[axis]==value]
                groups.append(dict(suite=suite,axis=axis,value=value,n=len(a),v2_success=sum(r[PRIMARY] for r in a),mcts_success=sum(r[PRIMARY] for r in bs),
                    v2_only=sum(c["winner"]=="thr_v2" for c in sub),mcts_only=sum(c["winner"]=="bm_mcts" for c in sub),
                    mcts_only_v2_reasons=dict(Counter(c["v2_reason"] for c in sub if c["winner"]=="bm_mcts")),label="post_hoc_descriptive_no_tests"))
        for left,right in (("thr","thr_ground"),("thr","forward"),("thr_v2","thr_ground"),("thr_v2","thr")):
            pairs=[(r,lookup[r["instance_id"],right]) for r in pool if r["method"]==left]
            tab=Counter((a[PRIMARY],b[PRIMARY]) for a,b in pairs)
            ablation.append(dict(suite=suite,left=left,right=right,n=len(pairs),left_success=sum(a[PRIMARY] for a,b in pairs),right_success=sum(b[PRIMARY] for a,b in pairs),
                both=tab[True,True],left_only=tab[True,False],right_only=tab[False,True],neither=tab[False,False],
                difference=(tab[True,False]-tab[False,True])/len(pairs),p_value=None,
                label="Codex3 post-hoc descriptive counts; no new confirmatory test",
                caveat="version-matched mode restriction under the frozen compute budget" if (left,right)==("thr","thr_ground") else
                    "combined mode availability and implementation version; not pure Air ablation" if right=="thr_ground" else "end-to-end frozen implementations"))
    csv_save("mcts_discordance_cases.csv",cases);csv_save("mcts_subgroup_diagnostics.csv",groups);csv_save("version_matched_ablation.csv",ablation)
    save("mechanism_diagnostics.json",dict(classification="post_hoc_read_only_descriptive",cases=cases,groups=groups,ablation=ablation,
        counterfactual_limit="State-cap categories do not establish that a larger THR budget would select/execute the successful MCTS sequence",
        phase77_limit="middle-window budget sweep has no 3000-state UNKNOWN; it cannot resolve the exposed 7.6 loose-window cases"))


LABELS=dict(zip(METHODS,("Static","Forward","Hybrid A* adaptation","BM-MCTS-style","THR-v1","THR-v2","Ground-only v1")))
COLORS={m:"#0072B2" if m=="thr_v2" else "#D55E00" if m=="bm_mcts" else "#555555" for m in METHODS}


def render():
    check(read(OUT/"statistics.json")["status"]=="MATCH" and read(OUT/"export_checks.json")["status"]=="MATCH","Audit must reconcile before rendering")
    os.environ.setdefault("MPLCONFIGDIR","/tmp/codex3-paper1-mpl")
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    p=read(OUT/"statistics.json")["results"]["7.6"];rows=read(OUT/"audited_rows.json");q=read(OUT/"statistics.json")["results"]["7.7"]
    revised=OUT/"revised";revised.mkdir(exist_ok=True);figures=revised/"figures";figures.mkdir(exist_ok=False)
    original=OUT/"codex1_original_materials";original.mkdir(exist_ok=False)
    for name in list(C1.glob("table_*.csv"))+list(C1.glob("*.tex"))+[C1/"paper1_results.md",C1/"figure_notes.md"]:
        shutil.copy2(name,original/name.name)
    shutil.copytree(C1/"figures",original/"figures")
    plot_values={}
    def export(fig,name,values):
        plot_values[name]=values
        for ext in ("svg","pdf","png"):fig.savefig(figures/f"{name}.{ext}",bbox_inches="tight",dpi=300,facecolor="white")
        plt.close(fig)
    with plt.rc_context({"font.size":10,"axes.spines.top":False,"axes.spines.right":False,"svg.fonttype":"none","pdf.fonttype":42}):
        fig,axs=plt.subplots(1,2,figsize=(12.3,4.4),sharey=True,constrained_layout=True);values={}
        for ax,s in zip(axs,("nominal","stress")):
            values[s]={}
            for i,m in enumerate(METHODS):
                r=p[s]["overall"][m];x=100*r["success_estimate"];lo,hi=[100*v for v in r["success_ci95"]]
                ax.errorbar(x,i,xerr=[[x-lo],[hi-x]],fmt="o",capsize=3,color=COLORS[m]);ax.text(102,i,f"{r['successes']}/{r['n']}",va="center",fontsize=9)
                values[s][m]=dict(successes=r["successes"],n=r["n"],estimate=x,ci=[lo,hi])
            ax.set_title(f"{s.capitalize()}: {384 if s=='nominal' else 96} matched entries");ax.set_xlim(-2,116);ax.set_xticks([0,25,50,75,100]);ax.set_xlabel("Delivery success (%) - Wilson 95% CI");ax.grid(axis="x",alpha=.2)
        axs[0].set_yticks(range(7),[LABELS[m] for m in METHODS]);axs[0].invert_yaxis();export(fig,"success",values)
        others=[m for m in METHODS if m!="thr_v2"];fig,axs=plt.subplots(1,2,figsize=(12.3,4.5),sharey=True,sharex=True,constrained_layout=True);values={}
        for ax,s in zip(axs,("nominal","stress")):
            values[s]={};ax.axvline(0,color="black",lw=.8)
            for i,m in enumerate(others):
                r=p[s]["comparisons"][m]["success_difference"];x=100*r["mean"];lo,hi=[100*v for v in r["ci95"]]
                ax.errorbar(x,i,xerr=[[x-lo],[hi-x]],fmt="o",capsize=3,color=COLORS[m]);values[s][m]=[x,lo,hi]
            ax.set_title(s.capitalize());ax.set_xlim(-25,65);ax.set_xlabel("THR-v2 minus comparator (percentage points)");ax.grid(axis="x",alpha=.2)
        axs[0].set_yticks(range(6),[LABELS[m] for m in others]);axs[0].invert_yaxis()
        fig.supxlabel("Pointwise 95% paired bootstrap CIs; original nominal Holm tests are a separate decision rule",fontsize=9);export(fig,"paired_effects",values)
        fig,axs=plt.subplots(1,2,figsize=(12.3,4.5),sharey=True,constrained_layout=True);values={}
        for ax,s in zip(axs,("nominal","stress")):
            values[s]={}
            for i,m in enumerate(METHODS):
                r=p[s]["overall"][m]["planning_latency_per_call_ms"];x=[r["median"],r["p90"],r["max"]];values[s][m]=x
                ax.plot([x[0],x[2]],[i,i],color=COLORS[m],alpha=.6);ax.plot(x[0],i,"o",color=COLORS[m]);ax.plot(x[1],i,"s",color=COLORS[m]);ax.plot(x[2],i,"|",color=COLORS[m],ms=10)
            ax.axvline(5000,color="#CC79A7",ls="--");ax.set_xscale("log");ax.set_title(s.capitalize());ax.set_xlabel("Decide wall latency (ms; log10 axis)");ax.grid(axis="x",alpha=.2)
        axs[0].set_yticks(range(7),[LABELS[m] for m in METHODS]);axs[0].invert_yaxis();fig.supxlabel("Circle p50; square p90; end tick max; dashed 5 s alarm. Different closed-loop callsets; no outlier deletion.",fontsize=8);export(fig,"compute",values)
        terms=[t for t in TERMS if any(p[s]["overall"][m]["terminations"][t] for s in ("nominal","stress") for m in METHODS)]
        palette=("#009E73","#D55E00","#777777","#E69F00","#CC79A7","#56B4E9","#F0E442","#444444")
        fig,axs=plt.subplots(1,2,figsize=(12.3,5.),sharey=True,constrained_layout=True);values={}
        for ax,s in zip(axs,("nominal","stress")):
            left=[0.]*7;values[s]={}
            for j,t in enumerate(terms):
                v=[100*p[s]["overall"][m]["terminations"][t]/p[s]["overall"][m]["n"] for m in METHODS]
                ax.barh(range(7),v,left=left,label=t,color=palette[j],edgecolor="white",lw=.3);left=[a+b for a,b in zip(left,v)];values[s][t]=v
            ax.set_xlim(0,100);ax.set_title(s.capitalize());ax.set_xlabel("All episode terminations (%)")
        axs[0].set_yticks(range(7),[LABELS[m] for m in METHODS]);axs[0].invert_yaxis();handles,labels=axs[0].get_legend_handles_labels();fig.legend(handles,labels,loc="lower center",bbox_to_anchor=(.5,-.10),ncol=3,fontsize=8);export(fig,"terminations",values)
        fig,axs=plt.subplots(1,2,figsize=(11.,4.),sharey=True,constrained_layout=True);values={}
        for ax,keys,title in zip(axs,(BM[:3],BM[3:]),("THR-v2 state budget","BM-MCTS-style simulation budget")):
            values[title]={}
            for m in keys:
                budget=int(m.split("_s")[-1] if m.startswith("thr") else m.split("_n")[-1]);r=q["budget"]["overall"][m];x=100*r["successes"]/r["n"];lo,hi=[100*v for v in r["success_ci95"]]
                ax.errorbar(budget,x,yerr=[[x-lo],[hi-x]],fmt="o",capsize=4,color="#0072B2" if m.startswith("thr") else "#D55E00");ax.annotate(f"{r['successes']}/32",(budget,x),xytext=(0,9),textcoords="offset points",ha="center",fontsize=8)
                values[title][m]=dict(budget=budget,successes=r["successes"],n=r["n"],ci=[lo,hi])
            levels=[1000,3000,12000] if keys==BM[:3] else [64,256,1024];ax.set_xscale("log");ax.set_xticks(levels,[str(v) for v in levels]);ax.minorticks_off();ax.set_ylim(0,100);ax.set_title(title);ax.set_xlabel("Budget (log axis)");ax.grid(axis="y",alpha=.2)
        axs[0].set_ylabel("Delivery success (%) - Wilson 95% CI");fig.supxlabel("Exploratory: same 32 entries, not independent repetitions. Frozen defaults remain 3000 / 256.",fontsize=9);export(fig,"exploratory_budget",values)
        fig,axs=plt.subplots(1,5,figsize=(14.2,3.7),sharey=True,constrained_layout=True);values={}
        for ax,m in zip(axs,RM):
            v=[[sum(r[PRIMARY] for r in rows if r["suite"]=="regime" and r["method"]==m and r["deadline_factor"]==d and r["hazard_factor"]==h) for h in (.5,1.,1.7)] for d in (1.05,1.5,2.25)]
            values[m]=v;im=ax.imshow(v,vmin=0,vmax=16,cmap="cividis",aspect="auto",interpolation="nearest")
            for i,j in ((i,j) for i in range(3) for j in range(3)):ax.text(j,i,str(v[i][j]),ha="center",va="center",color="white" if v[i][j]<8 else "black")
            ax.set_xticks(range(3),["0.5","1.0","1.7"]);ax.set_xlabel("Hazard speed");ax.set_title(LABELS.get("bm_mcts" if m.startswith("bm") else "thr_v2" if m.startswith("thr_v2") else m,m),fontsize=10)
        axs[0].set_yticks(range(3),["1.05","1.50","2.25"]);axs[0].set_ylabel("Deadline / nominal physical Tmin");fig.colorbar(im,ax=axs,label="Successes / 16 bases",ticks=[0,4,8,12,16],shrink=.65)
        fig.supxlabel("Exploratory: nine repeated conditions on the same 16 bases; not 144 independent samples.",fontsize=9);export(fig,"exploratory_regimes",values)
    for path in C1.glob("table_*.csv"):
        if path.name!="table_ablation.csv":shutil.copy2(path,revised/path.name)
    with (C1/"table_ablation.csv").open() as f:records=list(csv.DictReader(f));fields=list(records[0])
    for r in records:
        if r["mechanism"].startswith("cross_modal"):
            r["mechanism"]="combined mode availability + implementation: v2 full minus Ground-only v1"
            r["inference"]+="; version-confounded, not pure Air effect"
        elif r["mechanism"].startswith("deadline"):
            r["mechanism"]="deadline-aware accelerated implementation: THR-v2 minus Forward"
    with (revised/"table_ablation.csv").open("x",newline="") as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(records)
    diff="".join(difflib.unified_diff((C1/"table_ablation.csv").read_text().splitlines(True),(revised/"table_ablation.csv").read_text().splitlines(True),fromfile="Codex1/table_ablation.csv",tofile="Codex3/revised/table_ablation.csv"))
    (OUT/"ablation-interpretation.diff").write_text(diff)
    save("plot_values.json",plot_values)
    save("render_environment.json",dict(python=sys.version,numpy=__import__("numpy").__version__,matplotlib=matplotlib.__version__,standard_image=os.environ.get("HYBRID_STANDARD_IMAGE"),figures=6,exports=18,
        journal_specific_compliance="not assessed; target venue not specified",new_planner_calls=0,new_physics_worlds=0))


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("section",choices=("audit","diagnostics","render"));a=parser.parse_args()
    check(os.environ.get("HYBRID_STANDARD_IMAGE")==IMAGE,"Use standard offline Docker")
    {"audit":export_audit,"diagnostics":diagnostic_tables,"render":render}[a.section]()


if __name__=="__main__":main()
