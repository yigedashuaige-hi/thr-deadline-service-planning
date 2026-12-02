"""Figures and concise findings from completed, immutable mechanism evidence."""
from pathlib import Path
import csv,json,math,hashlib
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter,NullFormatter

R=Path(__file__).resolve().parent
def rows(path):
    with (R/path).open() as f:return list(csv.DictReader(f))
def save(fig,name):
    d=R/'figures';d.mkdir(exist_ok=True)
    for ax in fig.axes:
        if ax.get_xscale()=='log':
            ax.xaxis.set_major_formatter(FuncFormatter(lambda x,pos:f'{x:g}'));ax.xaxis.set_minor_formatter(NullFormatter())
        if ax.get_yscale()=='log':
            ax.yaxis.set_major_formatter(FuncFormatter(lambda x,pos:f'{x:g}'));ax.yaxis.set_minor_formatter(NullFormatter())
    fig.savefig(d/f'{name}.pdf',bbox_inches='tight',facecolor='white')
    fig.savefig(d/f'{name}.svg',bbox_inches='tight',facecolor='white')
    fig.savefig(d/f'{name}.png',bbox_inches='tight',facecolor='white',dpi=300)
    plt.close(fig)

def make():
    old=json.loads((R/'existing/analysis.json').read_text());new=json.loads((R/'new/analysis.json').read_text())
    assert new['status']=='COMPLETE' and not new['unanticipated_errors']
    plt.rcParams.update({'font.family':'sans-serif','font.sans-serif':['DejaVu Sans'],'font.size':8,'axes.titlesize':8,'axes.labelsize':8,
        'xtick.labelsize':7,'ytick.labelsize':7,'legend.fontsize':7,'axes.spines.top':False,'axes.spines.right':False,
        'svg.fonttype':'none','pdf.fonttype':42})
    teal='#008d7c';amber='#d28e32';gray='#8b979c';ink='#273842'
    data=rows('existing/paired_features.csv');reg=rows('new/regimes.csv');costs=rows('new/disjoint_costs.csv');pred=rows('new/heldout_cost_predictions.csv')
    fig,ax=plt.subplots(1,3,figsize=(7.2,2.65),constrained_layout=True)
    for family,color,marker in [('THR',teal,'o'),('TD-Astar',amber,'x')]:
        subset=[r for r in data if r['searcher']==family]
        ax[0].scatter([1+float(r['queries']) for r in subset],[float(r['speedup']) for r in subset],c=color,marker=marker,s=13,alpha=.7,label=family)
        ax[1].scatter([float(r['hits']) for r in subset],[float(r['gain_ms']) for r in subset],c=color,marker=marker,s=13,alpha=.7)
    ax[0].set(xscale='log',yscale='log',xlabel='Occupancy queries + 1',ylabel='Direct / Windows time',title='(a) Existing 72 inputs')
    ax[0].set_yticks([.5,1,2,4]);ax[0].set_ylim(.25,max(8,max(float(r['speedup']) for r in data)*1.1))
    ax[0].axhline(1,color=gray,lw=.8,ls='--');ax[0].legend(frameon=False)
    ax[1].set(xlabel='Window cache hits',ylabel='Direct − Windows (ms)',title='(b) Exposed association');ax[1].axhline(0,color=gray,lw=.8,ls='--')
    subset=[r for r in data if r['searcher']=='THR']
    for group,offset in [('lower_75pct',-.18),('upper_25pct',.18)]:
        rr=[r for r in subset if (float(r['expanded'])>17)==(group=='upper_25pct')]
        vals=[np.mean([float(r[k]) for r in rr]) for k in ('profile_direct_feasible_ms','profile_build_inclusive_ms','profile_nonbuild_ms')]
        label='≤17 expansions' if group=='lower_75pct' else '>17 expansions'
        color=teal if group=='lower_75pct' else amber
        ax[2].bar(0+offset,vals[0],width=.32,color=color,label=label)
        ax[2].bar(1+offset,vals[1],width=.32,color=color)
        ax[2].bar(1+offset,vals[2],bottom=vals[1],width=.32,color=gray,hatch='//')
    ax[2].set(xticks=[0,1],xticklabels=['Direct','Windows'],ylabel='Mean profiled occupancy (ms)',title='(c) Disjoint build + remainder')
    from matplotlib.patches import Patch
    handles,labels=ax[2].get_legend_handles_labels();handles.append(Patch(facecolor=gray,hatch='//'));labels.append('Nonbuild remainder')
    ax[2].legend(handles,labels,frameon=False,fontsize=6.5,loc='upper left',bbox_to_anchor=(0,-.23))
    save(fig,'existing_load_and_reuse')
    fig,ax=plt.subplots(1,3,figsize=(7.2,2.6),constrained_layout=True)
    for a,family in zip(ax,('short_ground','long_ground','vertical')):
        for refresh,color,marker in [('False',teal,'o'),('True',amber,'s')]:
            rr=sorted([r for r in reg if r['family']==family and r['unique']=='1' and r['refresh']==refresh and r['arithmetic']=='canonical'],key=lambda r:int(r['queries']))
            x=np.array([int(r['queries']) for r in rr]);y=np.array([float(r['median_gain_ms']) for r in rr])
            low=np.array([float(r['gain_q25_ms']) for r in rr]);high=np.array([float(r['gain_q75_ms']) for r in rr])
            a.errorbar(x,y,yerr=[y-low,high-y],fmt=marker+'-',lw=1,color=color,ms=3,capsize=2,label='One forecast refresh' if refresh=='True' else 'Same forecast')
        a.axhline(0,color=gray,lw=.8,ls='--');a.set(xscale='log',xlabel='Queries (one distinct action)',title=family.replace('_',' ').capitalize());a.set_xticks([1,8,32])
    ax[0].set_ylabel('Direct − Windows (ms)');ax[2].legend(frameon=False,loc='best')
    save(fig,'controlled_query_and_refresh')
    fig,ax=plt.subplots(1,2,figsize=(7.2,2.9),constrained_layout=True)
    labels=[];bottom=np.zeros(6);colors=[teal,'#b5d9d2',amber,'#ead0a9',gray,'#ccd4d7']
    parts=['initial_build_ms','refresh_build_ms','initial_init_ms','refresh_init_ms','query_nonbuild_ms','loop_guard_bookkeeping_ms']
    groups=[]
    for condition,refresh,arith in [('Fixed',False,'canonical'),('Refresh',True,'canonical'),('Fallback',False,'fractional_nextafter')]:
        for m in ('Direct','Windows'):
            rr=[r for r in costs if r['method']==m and r['queries']=='32' and r['unique']=='1' and r['refresh']==str(refresh) and r['arithmetic']==arith and not r['error']]
            groups.append(rr);labels.append(condition+'\n'+m)
    for part,color in zip(parts,colors):
        value=np.array([np.mean([float(r[part]) for r in rr]) for rr in groups])
        ax[0].bar(range(6),value,bottom=bottom,color=color,label=part.replace('_ms','').replace('_',' '));bottom+=value
    ax[0].set(xticks=range(6),xticklabels=labels,ylabel='Mean instrumented stream (ms)',title='(a) Disjoint measured costs')
    plt.setp(ax[0].get_xticklabels(),rotation=35,ha='right',rotation_mode='anchor')
    a=np.array([float(x['predicted_gain_ms']) for x in pred]);b=np.array([float(x['actual_gain_ms']) for x in pred])
    ax[1].scatter(a,b,s=10,c=teal,alpha=.6);bounds=[min(a.min(),b.min()),max(a.max(),b.max())]
    ax[1].plot(bounds,bounds,'--',color=gray,lw=.8);ax[1].axhline(0,color=gray,lw=.6);ax[1].axvline(0,color=gray,lw=.6)
    ax[1].set(xlabel='Calibrated model gain (ms)',ylabel='Measured gain (ms)',title='(b) Separate target timing repeats')
    ax[0].legend(frameon=False,fontsize=6.5,loc='upper left',bbox_to_anchor=(0,-.32),ncol=2)
    save(fig,'cost_accounting_and_prediction')
    groups=old['groups'];lines=['# Departure-window compilation regimes','', '**COMPLETE — mechanism supplement, not a delivery experiment.**','',
        'No original E0/E1 protocol/result, frozen planner or manuscript was modified. No new mission, physics world, MCTS budget sweep or review agent.','',
        '## Existing exposed evidence','',
        '|Searcher|Group|Inputs / bases|Median queries|Median gain ms|Median speedup|Windows faster|All three repeats faster|',
        '|---|---|---:|---:|---:|---:|---:|---:|']
    for r in groups:
        lines.append(f"|{r['searcher']}|{r['group']}|{r['n_inputs']}/{r['n_bases']}|{r['median_queries']:.1f}|{r['median_gain_ms']:.3f}|{r['median_speedup']:.3f}|{r['windows_faster']}|{r['all_three_repetitions_faster']}|")
    lines+=['','The >17-expansion group is an exposed, tied upper-quartile subgroup:16inputs, not a registered primary. Its association does not isolate query reuse from unique builds or geometry. All72inputs remain in the overall analysis. Cache-hit rank association is stronger than raw expansion association, while returned-path complexity is a weak proxy for examined occupancy. No old within-decision refresh or fallback occurred. TD records path tokens but not full swept witness geometry; that missing field is not zero.',
        '', '## Controlled occupancy streams','',
        f"All{new['paired_workloads']}paired workloads completed:1440uninstrumented streams plus480separate instrumented streams over8reused public bases. Actual predicate invocations={new['total_actual_predicate_calls']}; cap streams={new['capped_streams']}; noncap predicate mismatches={new['noncap_mismatches']}. These are controlled query sequences, not new independent scenes or rescue outcomes.",
        '', '|Family|Queries|Distinct actions|Refresh|Arithmetic|Median gain ms|Median speedup|Wins /8|All-repeat wins|',
        '|---|---:|---:|---|---|---:|---:|---:|---:|']
    for r in reg:
        lines.append(f"|{r['family']}|{r['queries']}|{r['unique']}|{r['refresh']}|{r['arithmetic']}|{float(r['median_gain_ms']):.3f}|{float(r['median_speedup']):.3f}|{r['workloads_windows_faster']}|{r['all_repeats_faster']}|")
    model=new['model']
    lines+=['','## Cost model and attribution','',
        'For an epoch e, useful cost balance is sum over actual queries of their Direct costs, versus initial/refresh builds plus each compiled lookup/fallback and cache-lifecycle costs. The simple N*Cq versus B+N*L+R form assumes representative per-query costs and does not make them constant across all actions or forecasts. N alone is insufficient: number of distinct actions, frame-mask sharing, early rejection, refresh cadence and fallback arithmetic also matter.',
        '', f"Calibration uses24separate instrumented N8/U1/stable workloads, then predicts{model['prediction_workloads']}other canonical workloads against uninstrumented timing repeats. Sign accuracy={100*model['sign_accuracy']:.1f}%; MAE={model['mean_absolute_error_ms']:.3f}ms; median absolute error={model['median_absolute_error_ms']:.3f}ms. This is a held-condition diagnostic of a simple cost approximation, not a universal break-even bound; no empirical padding was fitted.",
        '', 'Disjoint stage tables reconcile initial constructor/build, refresh constructor/rebuild, nonbuild queries and loop/guard/bookkeeping to instrumented total. The inner build time is not added to outer feasible twice. Forecast issuer CPU is not measured here: refresh cost means applying an already issued observation and losing evaluator caches. Loading/assets/imports are fixed-input preparation outside these timers, so no deployment cold-start claim follows. Canonical and nextafter probes are not equally representative of actual solver arithmetic; old canonical records had zero fallback.',
        '', '## What the evidence supports','',
        '- Compilation is a portable amortization mechanism, shared by THR and independent TD-A*. It does not reduce search labels by itself.',
        '- Repeated expensive occupancy checks within a retained forecast/action cache can amortize construction; short/early-reject searches, many new actions, refresh and Direct fallback can remove that benefit. Consult every cell of the regime table rather than assume monotonic gains.',
        '- The exposed high-expansion subgroup is explanatory evidence, not a new confirmatory success result. Prior overall paired speedup and tail-p90 uncertainty remain unchanged; the original tail intervals span zero.',
        '- No universal query-count threshold, mission-delivery improvement, or THR-exclusive search advantage is established. MCTS budget sensitivity is deferred because it addresses a different question.',
        '', '## Reproduce and sources','',
        'From project root, use the original fixed Docker via scripts/dev_container.sh. New measurement is exclusive and refuses restart: streams.py freeze, then streams.py run. Do not rerun an existing ledger. For completed raw, run analyze.py --new and materials.py; existing-data reconstruction is analyze.py. Use python3 -c with runpy and add this result directory to sys.path. Complete protocol/source/input bindings are in freeze.json; raw answer sequences and every stream cost are in streams/. Existing correlations, groups and profile costs are in existing/; all new pairs, stage components, queries, calibration and predictions are in new/. No old study is re-labelled.',
        '', 'Scientific limits:8exposed bases; no unseen-scene inference; topology/scale coupled in query subset; profiles and instrumented stage calls differ from primary uninstrumented timing. Changes in U also change the actual action mix. The operator is feasible(), not a complete planner or onboard controller.']
    lines+=['','## Concrete break-even conditions and counterexamples','',
        'For the same long-Ground action and no refresh, one query loses on all8bases (median gain −26.780ms), while8queries win on all8 (median speedup3.219). At32queries/U1 the median speedup is12.169; switching to4distinct actions reduces it to3.452. For long-Ground N8/U1, one refresh reduces the median speedup to1.508 and retains2of8losses. Vertical actions can already benefit on one query; construction need not always lose at low N.',
        '', 'The forced nextafter arm bypasses compilation: all3families have32general fallbacks per workload, zero edge builds, and sample median speedups near1(shortGround.964,longGround1.039,vertical.986). It demonstrates a fallback mechanism, not its prevalence in real search; old72input records had zero fallback.',
        '', 'The largest constant-cost model counterexample is long-Ground base11,N128/U4,no refresh: predicted gain5193.412ms versus observed1131.468ms. Calibration uses the35.545s longest edge; the4-action mix also includes6.755s edges. Treating all queries as that first expensive action exaggerates amortization. For U1held conditions MAE=33.519ms versus317.924ms for U4. Thus high directional accuracy does not validate numerical cost bounds or a universal query threshold.',
        '', 'Refresh is not a pure isolated cache reset: the replacement snapshot changes predicates and also clears Direct caches. Absolute gain can increase even while Direct/Windows speedup falls. Individual phase counters and answer sequences expose this, so the report makes no blanket claim that refresh always reduces absolute savings.',
        '', 'Implementation deviation: the frozen protocol requested separate input-load/edge-preparation wall metadata, but the measurement script did not retain those timers. Those shared fixed-input preparation times are therefore UNKNOWN, not zero or reconstructed after the fact. They sit outside both conditions and do not alter the declared occupancy-stream comparison; no full cold-start or complete mission-cost claim is made. This limitation is preserved rather than retroactively editing the frozen protocol.']
    demand=rows('existing/closed_loop_demand.csv')
    lines+=['','## Existing E1 closed-loop query demand','',
        'Read-only aggregation of the already audited E1 call table; this is not a new mission run or paired fixed-input intervention. Later observations differ between methods. Build time is nested inside complete-decide time and is not added to it.',
        '', '|Method|Decide calls|Occupancy calls|Window hits|Calls without hits|Build / complete-decide time|',
        '|---|---:|---:|---:|---:|---:|']
    for r in demand:
        if r['window_hits']:
            lines.append(f"|{r['method']}|{r['decide_calls']}|{int(float(r['feasibility_calls']))}|{int(float(r['window_hits']))}|{r['zero_hit_work_calls']}|{100*float(r['build_fraction_of_all_decide_time']):.2f}%|")
    lines+=['','Windows build cost occupies approximately 85.7% of summed complete-decide wall time for each searcher, while about70.8%of their calls have no window-cache hit. This explains why aggregate construction overhead and localized high-reuse benefits coexist. All recorded general/boundary fallbacks are zero. Direct THR and TD-A* instead recorded 7,228,693 and 7,323,594 Forecast.query calls; these are lower-level queries, not equivalent units to feasible() calls. The measured fallback stress arm establishes a possible cost mechanism, not its frequency in these missions. Source and aggregation binding:existing/closed_loop_demand_source.json.']
    (R/'RESULTS.md').write_text('\n'.join(lines)+'\n')
    caption='''# Captions and source tables

1. **Exposed load and reuse.** All 72 fixed public inputs, 24 independent bases; both searchers retain paired timing/expansion outcomes. Speeds are ratios of per-input medians of three original process repeats. Panels(a,b) are post-hoc associations. Panel(c) shows mean instrumented outer occupancy cost: Direct total versus Windows inclusive build plus disjoint remainder, under the exploratory >17-expansion split. Profile time is not primary timing. Source:existing/paired_features.csv.
2. **Controlled query and refresh conditions.** Uninstrumented Direct-minus-Windows stream time, median and interquartile range across 8 reused public bases, U1. All action families and losses are retained. N queries is not a number of scenes; all other U/fallback cells are in the complete regime table. Issued forecast replacement changes available predicates as well as cache lifetime, identically for both evaluators. Source:new/regimes.csv and paired_streams.csv. No rescue outcome or waiting action.
3. **Accounting and model limits.** (a) Mean disjoint costs for N32/U1 across all 24 base/family assets; instrumentation is separate from primary timing. Nonbuild includes lookup/wrappers or Direct fallback. Refresh is evaluator replacement/rebuild, not forecast-production CPU. (b) Predictions from separate N8/U1 calibration versus uninstrumented target timings; diagonal is agreement, not a confidence envelope. Source:new/disjoint_costs.csv and heldout_cost_predictions.csv. No universal success/cost bound.
'''
    (R/'figures/CAPTIONS.md').write_text(caption)
    paths=[R/'PROTOCOL.md',R/'analyze.py',R/'materials.py',R/'freeze.json']+list((R/'existing').glob('*.csv'))+list((R/'new').glob('*.csv'))
    (R/'figures/SOURCES.json').write_text(json.dumps({str(p.relative_to(R)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},indent=2)+'\n')
    english=f'''# English mechanism supplement — not inserted into a manuscript

Departure-window compilation exhibits a workload-dependent cost tradeoff. Across the original 72 fixed inputs from 24 bases, the exploratory >17-expansion subgroup contained 16 inputs. Windows was faster on 13 of 16 inputs for both THR and independent TD-A*, with median paired speedups of 1.645 and 1.631. Query reuse was more closely associated with speedup than raw expansion count. These exposed subgroup descriptions do not replace the registered overall results or establish a causal expansion threshold.

A separate bounded occupancy experiment used 8 reused public bases and 240 paired query workloads, with 1440 uninstrumented and 480 separately instrumented streams. It varied query demand, distinct actions, one issued-forecast replacement, swept-action family and declared numerical fallback. Direct/Windows predicates were compared query-by-query; no search algorithm or mission was run. Complete regime tables retain all costs, losses and caps. Disjoint accounting separates initial/refresh construction from nonbuild queries and evaluator/loop costs; nested build and query times are never added twice.

The simple amortization model was calibrated on 24 instrumented low-demand conditions and tested against {model['prediction_workloads']} other canonical workloads' uninstrumented timings. Gain-sign agreement was {100*model['sign_accuracy']:.1f}%, with mean absolute error {model['mean_absolute_error_ms']:.2f} ms. This tests an explanatory approximation, not a universal constant-cost law. Early rejection, shared frame masks, heterogeneous actions and invalidation constrain break-even predictions. Benefits therefore require sufficient costly query reuse within a cache lifetime; compilation is a shared feasibility mechanism rather than a THR-exclusive reduction in search states. The evidence supplies no new delivery-rate, unseen-scene or onboard-realtime conclusion.
'''
    english+='''
Existing E1 call records provide context for these controlled costs. Window construction accounts for 85.7% of summed complete-decision time in both compiled searchers; approximately 70.8–70.9% of decisions have no window-cache hit. Costly construction and concentrated reuse therefore coexist. These are read-only demand summaries of closed-loop missions with different later observations, not paired computational interventions.

The measurement script omitted the separately requested input-load and shared-asset preparation timers. Those preparation costs remain unknown and outside both fixed-input conditions. The reported streams support predicate-level amortization comparisons, without a deployment cold-start or complete mission-cost conclusion. All numerical fallback cases, refresh losses and cost-model counterexamples are retained in the accompanying tables.
'''
    (R/'ENGLISH_MATERIAL.md').write_text(english)
    print(json.dumps(dict(status='MATERIALS_COMPLETE',figure_count=3),indent=2))

if __name__=='__main__':make()
