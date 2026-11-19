"""Publication materials from verified existing evidence; no new inference/runs."""
import os
os.environ.setdefault("MPLCONFIGDIR", "/tmp/paper1-matplotlib")
import argparse
import json
from pathlib import Path

from .phase8b_evidence import OUTPUT, PROTOCOL, read

METHODS = ("static", "forward", "hybrid_astar", "bm_mcts", "thr", "thr_v2", "thr_ground")
LABELS = dict(zip(METHODS, ("Static", "Forward", "Hybrid A*", "BM-MCTS", "THR-v1", "THR-v2", "Ground-only (v1)")))
COLORS = {m: ("#0072B2" if m=="thr_v2" else "#D55E00" if m=="bm_mcts" else "#555555") for m in METHODS}


def make_materials(root):
    check = read(root / "verification.json")
    if check["status"] != "REPRODUCED" or check["protocol"] != PROTOCOL:
        raise ValueError("evidence must reproduce before publication extraction")
    if read(root / "raw_record_checks.json")["status"] != "MATCH":
        raise ValueError("raw records must reconcile before publication extraction")
    p = read(root / "verified_phase7_6_analysis.json")
    q = read(root / "verified_phase7_7_analysis.json")
    figures = root / "figures"
    figures.mkdir(exist_ok=False)
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
                         "svg.fonttype": "none", "pdf.fonttype": 42})

    def export(fig, name):
        for ext in ("svg", "pdf", "png"):
            fig.savefig(figures / f"{name}.{ext}", bbox_inches="tight", dpi=200)
        plt.close(fig)

    fig, axes = plt.subplots(1, 2, figsize=(11.3, 4.3), sharex=True, sharey=True, constrained_layout=True)
    for ax, s, n in zip(axes, ("nominal", "stress"), (384, 96)):
        for i, m in enumerate(METHODS):
            r = p["overall"][s][m]; mean=r["success_estimate"]*100
            lo,hi = [x*100 for x in r["success_ci95"]]
            ax.errorbar(mean, i, xerr=[[max(0,mean-lo)], [max(0,hi-mean)]], fmt="o", color=COLORS[m], capsize=3)
            ax.text(101, i, f"{r['successes']}/{n}", va="center", fontsize=9)
        ax.set_title(f"{s.capitalize()} — {n} matched entries")
        ax.set_xlabel("Delivery success (%) · Wilson 95% CI")
        ax.set_xlim(-2, 116); ax.set_xticks([0,25,50,75,100]); ax.grid(axis="x", alpha=.2)
    axes[0].set_yticks(range(7), [LABELS[m] for m in METHODS]); axes[0].invert_yaxis()
    export(fig, "success")

    others = [m for m in METHODS if m!="thr_v2"]
    fig, axes=plt.subplots(1,2,figsize=(11.4,4.3),sharey=True,constrained_layout=True)
    for ax,s in zip(axes,("nominal","stress")):
        ax.axvline(0,color="black",lw=.8)
        for i,m in enumerate(others):
            r=p["comparisons"][s][m]; d=r["success_difference"]
            mean=100*d["mean"]; lo,hi=[100*x for x in d["ci95"]]
            ax.errorbar(mean,i,xerr=[[mean-lo],[hi-mean]],fmt="o",capsize=3,color=COLORS[m])
        ax.set_title(s.capitalize()); ax.set_xlabel("THR-v2 − comparator (percentage points)")
        ax.grid(axis="x",alpha=.2)
    axes[0].set_yticks(range(6),[LABELS[m] for m in others]);axes[0].invert_yaxis()
    fig.supxlabel("Pointwise paired 95% bootstrap CI; original three-test Holm family only in nominal",fontsize=9)
    export(fig,"paired_effects")

    fig,axes=plt.subplots(1,2,figsize=(11.5,4.6),sharey=True,constrained_layout=True)
    for ax,s in zip(axes,("nominal","stress")):
        for i,m in enumerate(METHODS):
            d=p["overall"][s][m]["planning_latency_per_call_ms"]
            ax.plot([d["median"],d["max"]],[i,i],color=COLORS[m],alpha=.6)
            ax.plot(d["median"],i,"o",color=COLORS[m]);ax.plot(d["p90"],i,"s",color=COLORS[m]);ax.plot(d["max"],i,"|",color=COLORS[m],ms=10)
        ax.axvline(5000,color="#CC79A7",ls="--",lw=1)
        ax.set_xscale("log");ax.set_xlabel("Decide wall latency (ms, log scale)");ax.set_title(s.capitalize());ax.grid(axis="x",alpha=.2)
    axes[0].set_yticks(range(7),[LABELS[m] for m in METHODS]);axes[0].invert_yaxis()
    fig.supxlabel("Circle: p50 · square: p90 · end tick: max · dashed: 5 s cap; all observations retained",fontsize=9)
    export(fig,"compute")

    terms=[t for t in p["overall"]["nominal"]["thr_v2"]["terminations"] if any(
        p["overall"][s][m]["terminations"][t] for s in ("nominal","stress") for m in METHODS)]
    palette=("#CC79A7","#009E73","#E69F00","#D55E00","#777777","#56B4E9","#F0E442","#444444")
    fig,axes=plt.subplots(1,2,figsize=(11.5,4.8),sharey=True,constrained_layout=True)
    for ax,s in zip(axes,("nominal","stress")):
        left=[0.]*7
        for j,t in enumerate(terms):
            vals=[100*p["overall"][s][m]["terminations"][t]/p["overall"][s][m]["n"] for m in METHODS]
            ax.barh(range(7),vals,left=left,label=t,color=palette[j],edgecolor="white",linewidth=.3)
            left=[a+b for a,b in zip(left,vals)]
        ax.set_title(s.capitalize());ax.set_xlabel("All episode terminations (%)");ax.set_xlim(0,100)
    axes[0].set_yticks(range(7),[LABELS[m] for m in METHODS]);axes[0].invert_yaxis()
    handles,labels=axes[0].get_legend_handles_labels()
    fig.legend(handles,labels,loc="lower center",ncol=3,fontsize=8,bbox_to_anchor=(.5,-.10))
    export(fig,"terminations")

    fig,axes=plt.subplots(1,2,figsize=(10,3.8),sharey=True,constrained_layout=True)
    for ax,keys,title in zip(axes,(("thr_v2_s1000","thr_v2_s3000","thr_v2_s12000"),
        ("bm_mcts_n64","bm_mcts_n256","bm_mcts_n1024")),("THR state budget","MCTS simulation budget")):
        for i,m in enumerate(keys):
            d=q["budget"][m];mean=100*d["success_estimate"];lo,hi=[100*x for x in d["success_ci95"]]
            ax.errorbar(i,mean,yerr=[[mean-lo],[hi-mean]],fmt="o",capsize=4,color="#0072B2" if m.startswith("thr") else "#D55E00")
            ax.text(i,mean+2,f"{d['successes']}/32",ha="center",fontsize=8)
        ax.set_xticks(range(3),[k.split("s")[-1] if k.startswith("thr") else k.split("n")[-1] for k in keys])
        ax.set_title(title);ax.set_ylim(20,100);ax.grid(axis="y",alpha=.2)
    axes[0].set_ylabel("Delivery success (%) · Wilson 95% CI")
    fig.supxlabel("Exploratory: same 32 entries across variants; defaults remain 3000 / 256",fontsize=9)
    export(fig,"exploratory_budget")

    methods=("static","forward","bm_mcts_n256","thr_v2_s3000","thr_ground")
    fig,axes=plt.subplots(1,5,figsize=(13,3.7),sharey=True,constrained_layout=True)
    image=None
    for ax,m in zip(axes,methods):
        vals=[[q["regime_cells"][f"d{d}-h{h}"]["methods"][m]["successes"] for h in (.5,1.,1.7)] for d in (1.05,1.5,2.25)]
        image=ax.imshow(vals,vmin=0,vmax=16,cmap="cividis",aspect="auto")
        for i in range(3):
            for j in range(3):ax.text(j,i,str(vals[i][j]),ha="center",va="center",color="white" if vals[i][j]<8 else "black")
        ax.set_title({"bm_mcts_n256":"BM-MCTS", "thr_v2_s3000":"THR-v2"}.get(m,LABELS.get(m,m)))
        ax.set_xticks(range(3),["0.5","1.0","1.7"]);ax.set_xlabel("Hazard speed")
    axes[0].set_yticks(range(3),["1.05","1.50","2.25"]);axes[0].set_ylabel("Deadline / physical Tmin")
    fig.colorbar(image,ax=axes,label="Successes / 16 bases",shrink=.65)
    fig.supxlabel("Exploratory repeated conditions on 16 bases; not 144 independent realizations",fontsize=9)
    export(fig,"exploratory_regimes")
    latex_tables(root,p)
    manuscript(root,p,q)
    (root/"figure_notes.md").write_text("""# Figure definitions

All figures derive from reproduced original analyses; no new tests or samples.
`success`: Wilson intervals per method/stratum, all seven methods retained.
`paired_effects`: original pointwise paired intervals; not simultaneous intervals.
`compute`: all calls, p50/p90/max, different callsets; never independent n=calls.
`terminations`: every episode, including all failures and UNKNOWN.
`exploratory_budget`: 32 entries, repeated six variants; original Wilson intervals.
`exploratory_regimes`: counts per fixed condition, same16 clustered bases.
Standalone SVG/PDF/PNG exports accompany source CSVs. None contains HF evidence.
""")
    print(json.dumps(dict(figures=6,exports=18,matplotlib=matplotlib.__version__,new_runs=0,root=str(root))))


def latex_tables(root,p):
    def emit(name,header,rows,cols):
        (root/f"{name}.tex").write_text("\\begin{tabular}{"+cols+"}\n\\hline\n"+header+" \\\\\n\\hline\n"+
            "\n".join(" & ".join(r)+" \\\\" for r in rows)+"\n\\hline\n\\end{tabular}\n")
    rows=[]
    for m in METHODS:
        vals=[]
        for s in ("nominal","stress"):
            r=p["overall"][s][m];lo,hi=r["success_ci95"]
            vals.append(rf"{r['successes']}/{r['n']} ({100*r['success_estimate']:.1f}\%; [{100*lo:.1f},{100*hi:.1f}])")
        rows.append([LABELS[m],*vals])
    emit("success_table","Method & Nominal & Stress",rows,"lrr")
    rows=[]
    for s in ("nominal","stress"):
        for m in METHODS:
            r=p["overall"][s][m];d=r["planning_latency_per_call_ms"];e=r["secondary"]["planning_latency_total_ms"]
            rows.append([s,LABELS[m],f"{d['median']:.1f}/{d['p90']:.1f}/{d['max']:.1f}",
                f"{e['mean']:.1f}/{e['p90']:.1f}/{e['max']:.1f}",str(r["episode_cap"]["count"]),str(r["unknown"]["count"])])
    emit("compute_table","Stratum & Method & Call p50/p90/max ms & Episode mean/p90/max ms & Cap & UNKNOWN",rows,"llrrrr")
    rows=[]
    for s in ("nominal","stress"):
        for m in METHODS:
            if m=="thr_v2":continue
            r=p["comparisons"][s][m];d=r["success_difference"];lo,hi=d["ci95"]
            rows.append([s,LABELS[m],f"{100*d['mean']:+.2f} [{100*lo:.2f},{100*hi:.2f}]",
                f"{r['left_only_success']}/{r['right_only_success']}","descriptive" if r["p_holm"] is None else f"{r['p_holm']:.3g}"])
    emit("paired_table",r"Stratum & v2 minus & Difference pp [paired95\% CI] & v2-only/other-only & Holm p",rows,"llrrr")


def manuscript(root,p,q):
    lines=["# Paper1 experiment and limitations draft — fast-only scope", "",
        "Status: Codex1 evidence reproduction complete; independent Codex3 protocol/statistical audit PENDING. This is an experiment-section draft, not an independently approved or submitted paper.", "",
        "## Design and evidence", "",
        "We evaluate time-dependent hybrid reachability in the frozen dynamic-hybrid-rescue-v2 fast simulator. The primary outcome is delivery service completed while stationary in GROUND mode by the mission deadline. All methods share the route graph, issued immutable forecast, execution backend, energy model, transition checks and service definition. Forecast-based certificates are conditional on that public model and finite candidate graph; they do not guarantee delivery under realized execution.", "",
        "Phase7.6 preregistered 384 nominal entries and 96 independent stress entries, each matched across seven methods (3360 runs). The strata are not pooled. Nominal balances four families, two topologies and three mission windows at scale1; stress balances the same families/topologies with scales2/3. Original seeds, budgets, method-order rotation and serial Docker controls are retained. No new planner performance experiments were run for this scope revision. Exact paired McNemar with Holm correction covers the three original nominal comparisons; pointwise paired CIs use the original stratified bootstrap. BM-MCTS is a descriptive external comparator, not a powered superiority or equivalence comparison.", "",
        "## Main task outcomes", "", "|Method|Nominal success|Stress success|", "|---|---:|---:|"]
    for m in METHODS:
        n=p["overall"]["nominal"][m];s=p["overall"]["stress"][m]
        lines.append(f"|{LABELS[m]}|{n['successes']}/384|{s['successes']}/96|")
    lines += ["", "THR-v2 achieved 295/384 nominal deliveries, compared with 244 for Forward, 252 for THR-v1 and 139 for Ground-only. The corresponding paired differences were +13.28, +11.20 and +40.62 percentage points; all three original Holm-adjusted tests reject at familywise .05. These comparisons support deadline-viability, implementation and cross-modal effects within the frozen benchmark. Ground-only uses the original v1 computation implementation, so its ablation is not computationally symmetric.", "",
        "BM-MCTS delivered 299/384 nominal versus THR-v2's 295: v2−MCTS −1.04pp, pointwise95%CI [−2.60,0.26]. This does not establish equivalence. In stress, BM-MCTS delivered 72/96 versus 59/96: −13.54pp [−19.79,−7.29], a retained disadvantage for THR-v2. Neither the primary comparator nor samples/configurations were changed after seeing these results. The full paired table includes Static and Hybrid A* as well as all favorable and adverse contrasts.", "",
        "## Computation, certificates and failures", "",
        "THR-v2's stress episode wall caps fell from 32/96 for v1 to 0/96, and UNKNOWN from 32/96 to 14/96 (the original separate two-test Holm family). Nominal UNKNOWN remains 5/384; stress UNKNOWN remains 14/96, all state-limit cases. The 3000-state cap was not increased. Observed zero wall caps does not prove a zero population cap rate or onboard realtime operation. Matched non-wall-interrupted decisions were identical in 1629/1629 recorded common-input comparisons; this is finite runtime regression evidence, not universal equivalence testing.", "",
        "THR-v2 per-call p50/p90/max was 50.6/95.8/155.8ms nominal and 102.4/233.4/387.2ms stress; v1 was 312.9/3265.6/5002.4 and 654.2/5000.1/5020.7ms. BM-MCTS was 186.9/1289.1/2535.2 and 293.8/1657.9/4078.0ms. Episode totals, episode maxima, all-method work counters and every outlier are retained in the compute tables. Calls differ after early termination and are not independent matched samples. No reliable fresh whole-process RSS evidence is available.", "",
        "THR-v2 terminated nominal episodes as 295 successes, 78 NOT_VIABLE, 5 UNKNOWN and 6 execution failures; stress as 59 successes, 22 NOT_VIABLE, 14 UNKNOWN and 1 execution failure. BM-MCTS terminated as 299 successes, 77 UNKNOWN and 8 execution failures nominal; 72 successes and 24 UNKNOWN stress. NOT_VIABLE concerns the current observed state/issued forecast and finite graph, whereas no complete sampled sequence is UNKNOWN, not an impossibility certificate. Failed delivery times/lateness remain censored; resource totals can be reduced by early failure and are not unconditional efficiency evidence.", "",
        "## Exploratory mechanisms and applicability", "",
        "Phase7.7's 912 runs remain separate exploratory evidence: 32 entries×6 budget variants and 16 bases×9 regime conditions×5 methods. The regime conditions are dependent within base; original base-cluster CIs are retained. The 1000-state THR variant delivered 14/32 versus 23/32 at both 3000 and 12000; all MCTS variants and adverse actuator outcomes are preserved. These curves do not revise defaults. Across 144 regime conditions on 16 bases, THR-v2 and BM-MCTS each delivered 123, Forward 64, Static 27 and Ground-only 29. Identical observed successes and degenerate intervals do not establish population equality. On joint successes THR delivery was slower than MCTS by 0.038 s [0.012,0.068]; no blanket resource-efficiency advantage is claimed.", "",
        "## HF integration boundary and limitations", "",
        "Phase8A remains NOT_CERTIFIED. Legal development evidence includes ACK-reference execution, common public-fee admission r2, three consecutive Ground handoffs and local 40 ms control checks. ABI4 reduced a fixed finite MODEL workload median 3.364→2.718s with 3856/3856 full state/detail checks. These are engineering/model results, not formal algorithm comparisons or physical transfer certification. Full future-entry physical Funnel, root/LAND finite successful entry time and full Ladder envelope+windows+search cold≤5s remain unclosed. Historical 1.447 s Transport stall has UNKNOWN root cause and is not retroactively explained by later local passes.", "",
        "Planning wall time is measured but does not advance the fast mission simulation clock. Deadline delivery therefore tests modeled traversal/hazard/service timing, not a physical system's deadline under computation and transport delay. The study does not validate complete Gazebo contact transfer, calibrated traction/energy, real robots, onboard memory or realtime deployment. High-fidelity success cannot be inferred from the fast statistics. Phase8A's unused 9/24/14 physics allowances are preserved without new consumption.", "",
        "## Evidence and reproducibility", "",
        "Original designs and analyses: docs/PHASE7_6_PROTOCOL.md, docs/PHASE7_7_PROTOCOL.md and the unmodified results/phase7_6-confirmatory-20261003 / results/phase7_7-mechanism-20261003 roots. Scope revision: docs/PHASE8B_PROTOCOL.md. New extraction/reproduction code: hybrid_benchmark/phase8b_evidence.py and phase8b_figures.py. All per-cell exports, failure categories, original analysis values and standalone figures accompany this draft. Codex3 must independently inspect the original protocol, pairing and statistical implementation; no claim of independent audit is made here.", ""]
    (root/"paper1_results.md").write_text("\n".join(lines))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("--root",type=Path,default=OUTPUT)
    make_materials(parser.parse_args().root)
