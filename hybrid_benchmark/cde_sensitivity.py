"""C: read-only exposed evidence sensitivity; never a new closed-loop success rate."""
import csv,json,math
from collections import defaultdict
from pathlib import Path
from .computation_modality import ROOT
from .phase6_statistics import quantile
from .phase7_6_power import exact_power


def main():
    root=Path(ROOT);out=root/'C-sensitivity';out.mkdir(exist_ok=False)
    rows=list(csv.DictReader(Path('results/phase8b-fast-only-20261020-v1/confirmatory_cells.csv').open()))
    exported=[]
    for r in rows:
        success=r['delivery_before_deadline_success']=='True'
        slack=float(r['deadline_s'])-float(r['delivery_time_s']) if success else None
        planning=float(r['planning_latency_total_ms'])/1000
        exported.append(dict(suite=r['suite'],base=r['instance_id'],method=r['method'],success=success,
            deadline_s=float(r['deadline_s']),delivery_slack_s=slack,planning_s=planning,
            threshold_slack_over_planning=None if slack is None or planning==0 else slack/planning,
            diagnostic_only=True))
    with (out/'old-confirmatory-slack.csv').open('x') as f:
        w=csv.DictWriter(f,fieldnames=list(exported[0]));w.writeheader();w.writerows(exported)
    summary={}
    for suite in ('nominal','stress'):
        summary[suite]={}
        for m in ('thr','thr_v2','forward','bm_mcts','thr_ground'):
            group=[r for r in exported if r['suite']==suite and r['method']==m]
            good=[r for r in group if r['success']]
            costs=[r['planning_s'] for r in group]
            summary[suite][m]=dict(n=len(group),successes=len(good),planning_p50_s=quantile(costs,.5),planning_p90_s=quantile(costs,.9),planning_max_s=max(costs),
                static_arithmetic_sensitivity=[dict(multiplier=k,n_delivered_slack_below_scaled_planning=sum(r['delivery_slack_s']<k*r['planning_s'] for r in good),denominator_success=len(good)) for k in (.25,.5,1,2,4)])
    # All old macro durations, including failed macros; no inference from survivors.
    macros=[]
    for r in rows:
        if r['method'] not in ('thr','thr_v2','forward','bm_mcts'):continue
        folder=Path(r['original_summary']).parent
        for line in (folder/'events.jsonl').read_text().splitlines():
            e=json.loads(line)
            if e['event_type']=='execution_result':
                p=e['payload'];macros.append(dict(suite=r['suite'],base=r['instance_id'],method=r['method'],segment=p['segment_id'],duration_s=p['end_time']-p['start_time'],mode=p['requested_mode']))
    with (out/'old-macro-durations.csv').open('x') as f:
        w=csv.DictWriter(f,fieldnames=list(macros[0]));w.writeheader();w.writerows(macros)
    power=[dict(n=n,left_only=b,right_only=c,alpha=.025,power=exact_power(n,b,c,.025)) for n in (192,288,384) for b,c in ((.18,.08),(.20,.10),(.14,.08),(.12,.10),(.08,.12))]
    (out/'analysis.json').write_text(json.dumps(dict(identity='SENSITIVITY_ANALYSIS / DIAGNOSTIC_ONLY',summary=summary,power=power,rows=len(rows),macro_rows=len(macros)),indent=2))
    (out/'REPORT.md').write_text('''# C — exposed-data sensitivity (DIAGNOSTIC_ONLY)

All 3360 old confirmatory cells are preserved; nominal384 and stress96 remain separate.
`old-confirmatory-slack.csv` reports delivery slack only where actual delivery exists.
The multiplier scan counts delivered old trajectories with slack below a scaled sum
of actual planning calls. These arithmetic flags are sensitivity diagnostics, not
new success rates: charging time changes hazard, issuance, routes and replanning.
Failures retain null delivery/slack. All wall outliers are retained.

Phase7.7 remains exploratory (912 cells); its regime bases are clustered16, not144
independent worlds. Budget summaries and timing/macro ratios are frozen in
`results/phase7_7-mechanism-20261003/analysis.json` and report.md. They motivate
measuring closed-loop charging without changing frozen budgets. Increasing MCTS
sampling already failed to guarantee more task success.

HF-lite's 33 macro decomposition is separately available in the completed
mechanism-analysis-v1 package. Its mean .52–.56s residual includes Admission,
terminal ZERO, TRACK differences and actual in-macro fees. These phases are not
measured fast costs and are not copied into D. Landing/0's .177–.184s predicted
Ground departure margin was lost after real execution; the same public nominal
window and actual fees explain a plausible sensitivity mechanism, not a replayed
Air outcome. Initial preparation and planning also consume arrival slack.

Dominant assumptions are public motion conservatism, actual host wall scheduling,
forecast update boundaries and unchanged deadlines. D tests the changed loop on
new inputs; E separately removes Air in the same accelerated implementation.
''')
    print(json.dumps(dict(rows=len(rows),macros=len(macros),power=power)))

if __name__=='__main__':main()
