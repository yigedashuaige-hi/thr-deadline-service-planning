"""Paper-ready, source-traceable material; never edits either frozen manuscript."""
from pathlib import Path
from collections import defaultdict,Counter
import csv,json,math
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from . import ROOT
from .methods import METHODS
R=Path(ROOT)
COLORS={'THR-Full':'#008b80','THR-Direct':'#6bb5a8','TD-Astar-Direct':'#91b2d5','TD-Astar-Windows':'#3f78a8',
        'BM-MCTS-style':'#d88c32','Forward':'#7e8c94','Ground-only-THR':'#9b78a5'}
LABELS={'THR-Full':'THR full','THR-Direct':'THR direct','TD-Astar-Direct':'TD-A* direct','TD-Astar-Windows':'TD-A* windows',
        'BM-MCTS-style':'BM-MCTS-style','Forward':'Forward','Ground-only-THR':'Ground-only THR'}
plt.rcParams.update({'font.family':'sans-serif','font.sans-serif':['DejaVu Sans'],'font.size':8,'axes.titlesize':9,
    'axes.labelsize':8,'xtick.labelsize':7,'ytick.labelsize':7,'legend.fontsize':7,'axes.spines.top':False,
    'axes.spines.right':False,'pdf.fonttype':42,'svg.fonttype':'none','savefig.dpi':300})

def rows(path):
    with Path(path).open() as f:return list(csv.DictReader(f))
def save(fig,name):
    d=R/'figures';d.mkdir(exist_ok=True)
    fig.savefig(d/(name+'.pdf'),bbox_inches='tight',facecolor='white')
    fig.savefig(d/(name+'.svg'),bbox_inches='tight',facecolor='white')
    fig.savefig(d/(name+'.png'),bbox_inches='tight',facecolor='white',dpi=300)
    plt.close(fig)

def make():
    for required in ('main-audit.json','degradation-audit.json','independent-statistics-audit.json'):
        assert json.loads((R/required).read_text())['status']=='PASSED'
    assert json.loads((R/'mechanism/analysis.json').read_text())['status']=='PASSED'
    data=json.loads((R/'analysis/statistics.json').read_text());m=[r for r in data['methods'] if r['suite']=='main'];lookup={r['method']:r for r in m}
    contrasts=[r for r in data['contrasts'] if r['suite']=='main'];episodes=rows(R/'analysis/episodes.csv');main=[r for r in episodes if r['suite']=='main'];calls=rows(R/'analysis/calls.csv')
    fig,ax=plt.subplots(1,2,figsize=(7.2,3.1),gridspec_kw={'width_ratios':[1.1,1]},constrained_layout=True)
    for i,name in enumerate(METHODS):
        r=lookup[name];ax[0].errorbar(i,r['rate']*100,yerr=[[100*(r['rate']-r['ci_low'])],[100*(r['ci_high']-r['rate'])]],fmt='o',color=COLORS[name],capsize=2)
    ax[0].set(ylim=(0,103),ylabel='Delivery by deadline (%)',title='(a) Main study: 576 paired bases',xticks=range(7),xticklabels=[LABELS[n] for n in METHODS]);plt.setp(ax[0].get_xticklabels(),rotation=45,ha='right')
    for i,r in enumerate(contrasts):
        ax[1].errorbar(r['difference_pp'],i,xerr=[[r['difference_pp']-r['ci_low_pp']],[r['ci_high_pp']-r['difference_pp']]],fmt='o',color=COLORS[r['right']],capsize=2)
    ax[1].axvline(0,color='#9ba6ab',ls='--',lw=.8);ax[1].set(yticks=range(len(contrasts)),yticklabels=[LABELS[r['right']] for r in contrasts],xlabel='THR full − comparator (percentage points)',title='(b) Pointwise paired 95% intervals');ax[1].invert_yaxis()
    save(fig,'E1_success_and_paired_difference')
    fig,ax=plt.subplots(1,2,figsize=(7.2,2.8),constrained_layout=True)
    for name in METHODS:
        vals=[];paid=[]
        for scale in (1,2,3):
            ids={r['base'] for r in main if r['method']==name and int(r['scale'])==scale}
            t=[float(r['latency_ms']) for r in calls if r['suite']=='main' and r['method']==name and r['base'] in ids]
            vals.append(np.percentile(t,90));paid.append(np.percentile([float(r['paid_s']) for r in main if r['method']==name and int(r['scale'])==scale],90))
        for a,v in zip(ax,[vals,paid]):a.plot((1,2,3),v,'o-',lw=1.1,ms=3,color=COLORS[name],label=LABELS[name])
    ax[0].set(xlabel='Graph scale',ylabel='Complete-decide p90 (ms)',yscale='log',xticks=(1,2,3),title='(a) Per-call compute, including failures')
    ax[1].set(xlabel='Graph scale',ylabel='Episode paid-fee p90 (s)',xticks=(1,2,3),title='(b) Actual charged control work')
    ax[1].legend(loc='best',frameon=False,ncol=1);save(fig,'E1_scale_computation_and_fees')
    mech=json.loads((R/'mechanism/analysis.json').read_text());agg=rows(R/'mechanism/aggregate.csv');profiles=rows(R/'mechanism/profile-costs.csv')
    fig,ax=plt.subplots(1,2,figsize=(7.2,2.8),constrained_layout=True);names=['THR-Full','THR-Direct','TD-Astar-Windows','TD-Astar-Direct']
    for i,name in enumerate(names):
        rs=[float(r['median_ms']) for r in agg if r['method']==name]
        ax[0].plot([i]*len(rs),rs,'.',ms=2,color=COLORS[name],alpha=.45);ax[0].plot(i,np.median(rs),'_',ms=16,mew=2,color='#24353d')
    ax[0].set(yscale='log',ylabel='Median complete-decide (ms)',xticks=range(4),xticklabels=[LABELS[n].replace(' ','\n',1) for n in names],title='(a) 72 fixed inputs, 24 independent bases')
    components=['static_and_swept_geometry','occupancy_and_windows','public_motion_model','issued_forecast_query','search_and_adapter','other_python_and_packing']
    palette=['#becfd7','#82bcb1','#9db6d2','#e1c890','#bdafce','#d9dfe2'];bottom=np.zeros(4)
    for component,color in zip(components,palette):
        v=[sum(float(r.get(component) or 0.) for r in profiles if r['method']==n) for n in names]
        totals=[sum(sum(float(r.get(c) or 0.) for c in components) for r in profiles if r['method']==n) for n in names]
        frac=np.array([100*a/b if b else 0. for a,b in zip(v,totals)])
        ax[1].bar(range(4),frac,bottom=bottom,color=color,label=component.replace('_',' '));bottom+=frac
    ax[1].set(ylabel='Exclusive profile self-time (%)',xticks=range(4),xticklabels=[LABELS[n].replace(' ','\n',1) for n in names],ylim=(0,100),title='(b) Separate instrumented calls')
    ax[1].legend(bbox_to_anchor=(1.02,1),loc='upper left',frameon=False);save(fig,'E1_fixed_input_mechanisms')
    sub=rows(R/'analysis/subgroups.csv');fig,ax=plt.subplots(1,2,figsize=(7.2,2.8),constrained_layout=True)
    cats=sorted({r['category'] for r in main})
    for name,offset in [('THR-Full',-.14),('Ground-only-THR',.14)]:
        yy=[next(r for r in sub if r['suite']=='main' and r['method']==name and r['factor']=='category' and r['value']==cat) for cat in cats]
        ax[0].bar(np.arange(4)+offset,[100*int(r['delivered'])/int(r['n']) for r in yy],width=.27,color=COLORS[name],label=LABELS[name])
    ax[0].set(xticks=range(4),xticklabels=[c.split('-')[0] for c in cats],ylabel='Delivery (%)',ylim=(0,103),title='(a) Hybrid versus Ground-only');ax[0].legend(frameon=False)
    for i,name in enumerate(('THR-Full','TD-Astar-Windows','BM-MCTS-style')):
        for regime,offset,marker in [('default',-.10,'o'),('degraded',.10,'s')]:
            rr=next(r for r in data['methods'] if r['suite']=='degradation' and r['regime']==regime and r['method']==name)
            ax[1].errorbar(i+offset,rr['rate']*100,yerr=[[100*(rr['rate']-rr['ci_low'])],[100*(rr['ci_high']-rr['rate'])]],fmt=marker,capsize=2,color=COLORS[name],mfc='white' if regime=='degraded' else COLORS[name],label=regime if i==0 else None)
    ax[1].set(xticks=range(3),xticklabels=['THR full','TD-A* windows','BM-MCTS-style'],ylabel='Delivery (%)',ylim=(0,103),title='(b) 96 separate paired bases');ax[1].legend(frameon=False);save(fig,'E1_modality_and_prediction_degradation')
    # Method-independent issued forecast illustration, fixed development category C3.
    from .design import entries,generate
    from .environment import Backend
    x=entries('development')[6];g=generate(x);o=Backend(g.scenario).observe();f=o.forecast
    fig,ax=plt.subplots(1,3,figsize=(7.2,2.2),constrained_layout=True)
    for a,t in zip(ax,(0,6,12)):
        frame=f.frames[round(t/.5)];grid=np.array([max(h.fire,h.smoke,h.road_probability,h.airspace_probability,h.site_probability) for h in frame]).reshape(f.layout.ny,f.layout.nx)
        im=a.imshow(grid,origin='lower',extent=(0,f.layout.width_m,0,f.layout.height_m),cmap='OrRd',vmin=0,vmax=1,alpha=.6,aspect='equal')
        for arc in g.graph.arcs:
            p,q=g.graph.point(arc.source),g.graph.point(arc.target);a.plot([p.x,q.x],[p.y,q.y],color='#81939d',lw=.6,zorder=2)
        for site in f.layout.transition_sites:a.plot(site.center.x,site.center.y,'o',mfc='white',mec='#517286',ms=2)
        a.set(title=f'Issued forecast, +{t}s',xlabel='x (m)',ylabel='y (m)');a.set_xlim(0,f.layout.width_m);a.set_ylim(0,f.layout.height_m)
    fig.colorbar(im,ax=list(ax),label='Max. public hazard / closure channel',fraction=.025,pad=.02)
    save(fig,'E1_public_disaster_forecast')
    # Complete failure counts retain every nonzero category (no disappearance of small stacks).
    fig,ax=plt.subplots(figsize=(7.2,3),constrained_layout=True);types=sorted({r['termination'] for r in main});left=np.zeros(7)
    palette={'DELIVERY_SUCCESS':'#008b80','NOT_VIABLE':'#8e9a9e','UNKNOWN':'#b38eb4','EXECUTION_FAILURE':'#e3a35f','DEADLINE_EXPIRED':'#a26f51','ENERGY_EXHAUSTED':'#7ca6c6','MACRO_LIMIT':'#d7c28c','PLANNER_STOP':'#b5bdc5'}
    for typ in types:
        vals=np.array([sum(r['termination']==typ for r in main if r['method']==m) for m in METHODS]);ax.barh(range(7),vals,left=left,color=palette[typ],label=typ.replace('_',' ').lower());left+=vals
    assert np.all(left==576);ax.set(yticks=range(7),yticklabels=[LABELS[n] for n in METHODS],xlabel='Episodes (one terminal outcome each)',title='All 4,032 main outcomes');ax.invert_yaxis();ax.legend(bbox_to_anchor=(1.01,1),loc='upper left',frameon=False);save(fig,'E1_complete_outcomes')
    # Source index uses actual frozen tables, no new values inferred from pixels.
    index={'E1_success_and_paired_difference':['analysis/methods.csv','analysis/contrasts.csv'],
           'E1_scale_computation_and_fees':['analysis/calls.csv','analysis/episodes.csv'],
           'E1_fixed_input_mechanisms':['mechanism/aggregate.csv','mechanism/profile-costs.csv'],
           'E1_modality_and_prediction_degradation':['analysis/subgroups.csv','analysis/methods.csv'],
           'E1_public_disaster_forecast':['frozen e1_public/design.py; fixed development base6; initial public Snapshot only'],
           'E1_complete_outcomes':['analysis/episodes.csv','analysis/terminations.csv']}
    (R/'figures/SOURCES.json').write_text(json.dumps(index,indent=2)+'\n')
    captions='''# Figure captions

1. **Public dynamic-disaster forecast.** Method-independent illustration from fixed C3 development base6, one immutable initial issued forecast at leads0/6/12s. Color is the maximum normalized hazard/closure channel, not a calibrated physical risk. Gray edges and circles show the shared candidate graph and geometric transition sites; actual temporal site legality is separately checked. No executed route or future truth is depicted.
2. **Delivery and paired differences.** Main n576 exogenous bases, seven methods, all4,032 outcomes. Marginal Wilson95% and stratified paired pointwise95% intervals. Three registered main contrasts have Holm3 p values in the table; other contrasts descriptive. Intervals crossing zero neither support superiority nor establish equivalence.
3. **Scale and charged computation.** All calls, including failed episodes, contribute to complete-decide p90. Episode paid-fee p90 includes the four frozen charged categories. Scale groups are descriptive; calls are not independent experimental units and wall timing is not onboard realtime.
4. **Fixed-input mechanism.** Seventy-two public inputs from24separate bases at three declared paid-prefix times, three process repetitions/configuration. Per-input median timings are plotted;24base clusters define the paired speedup interval. Profiles are separate instrumented calls; stacked fractions use disjoint exclusive self-time, not additive overlapping cumulative wall components. No delivery inference from fixed-input timing.
5. **Modal capability and forecast degradation.** Category-wise hybrid/Ground-only delivery is descriptive. Forecast study uses96additional exogenous bases, paired default/degraded conditions, three methods. Layout/truth/task/action streams are held fixed; later feedback can differ. Bars do not prove unexecuted routes physically impossible.
6. **Complete outcome distributions.** Every main episode contributes exactly one final category. Finite-model negative, sampling/horizon/budget UNKNOWN and execution-side failures remain distinct in the complete source CSV. Small nonzero segments are retained. No finite-model negative establishes real-world physical impossibility.
'''
    (R/'figures/CAPTIONS.md').write_text(captions)
    tex=['% Phase9 independent main; no historical pooling','\\begin{tabular}{lrrr}','\\toprule','Method & Delivery /576 & Decide p90 (ms) & State-cap episodes \\\\','\\midrule']
    for name in METHODS:
        r=lookup[name];tex.append(f"{LABELS[name]} & {r['delivered']} & {r['decide_p90_ms']:.2f} & {r['state_cap_episodes']} \\\\")
    tex+=['\\bottomrule','\\end{tabular}'];(R/'analysis/main_table.tex').write_text('\n'.join(tex)+'\n')
    full=lookup['THR-Full'];td=lookup['TD-Astar-Windows'];bm=lookup['BM-MCTS-style'];forward=lookup['Forward']
    mechanism_text='; '.join(f"{LABELS[c['method']]} direct/windows median speedup {c['median_speedup']:.3f} (base-cluster95%CI [{c['ci_low']:.3f},{c['ci_high']:.3f}])" for c in mech['clustered_speedup'])
    english=f'''# English experimental material — independent Phase9, not inserted into manuscripts

## Experimental setup
We evaluated seven fixed planning conditions on576 independently seeded E1-Public bases (4,032closed-loop runs), crossing four regional hazard classes, two graph topologies, three deadline categories, three graph scales, two intensities and four realizations. E1 introduces correlated propagating fire, reversible road/site restrictions, smoke and airspace hazards while preserving irreversible collapse, energy reserve and final Ground stationary service. Planners access issued public forecasts rather than future realizations. The existing computation-charged FAST clock pays preparation, forecast access, complete planning and dispatch. THR and independently implemented TD-A* each have matched direct and compiled-window variants. Configured search budgets, no-WAIT semantics and execution conditions are retained. A separate96-base paired forecast-degradation study contributes576runs. Main success comparisons use three preregistered McNemar tests with Holm correction; subgroup and secondary results are descriptive.

## Results
THR full delivered{full['delivered']}/576missions, TD-A* with shared windows{td['delivered']}/576, BM-MCTS-style{bm['delivered']}/576 and Forward{forward['delivered']}/576. Complete-decision p90 was{full['decide_p90_ms']:.2f},{td['decide_p90_ms']:.2f},{bm['decide_p90_ms']:.2f} and{forward['decide_p90_ms']:.2f}ms, respectively. The paired table reports all discordances and pointwise intervals, including every adverse comparison. In72fixed public inputs from24additional bases, {mechanism_text}. The descriptive searcher–window interaction ratio is{mech['searcher_window_interaction']['ratio']:.3f} (cluster95%CI [{mech['searcher_window_interaction']['ci_low']:.3f},{mech['searcher_window_interaction']['ci_high']:.3f}]). These controls isolate reusable occupancy computation from the closed-loop effects of charged time. Any benefit shared by TD-A* is attributed to the portable window mechanism rather than a THR-exclusive search advantage.

## Limitations
E1 is a synthetic public-process benchmark with two geometric templates; regional levels and process priors are not calibrated fire, atmospheric or structural models. The generator's publicly modeled calendar and forecast errors define a limited information setting. Computation changes later issued snapshots and time-keyed execution draws, so closed-loop outcomes are system-level effects. Some latent costs remain declared simulation infrastructure under the preserved clock. Phase-power energy and stopped macro execution do not establish battery calibration, continuous physical control, certified Gazebo transfer or onboard realtime. Prediction and mechanism cohorts remain separate from the main denominator; profile time is distinct from primary timing. Nonsignificant comparisons do not establish equivalence. Original Phase8C/HF evidence retains its own scope and all failures.
'''
    (R/'ENGLISH_EXPERIMENT_MATERIAL.md').write_text(english)
    env=rows(R/'environment-main.csv');e1=[r for r in env if r['environment']=='E1'];e0=[r for r in env if r['environment']=='E0']
    effect=dict(e1_reopenings=sum(int(r['ground_reopenings']) for r in e1),e0_reopenings=sum(int(r['ground_reopenings']) for r in e0),
                e1_dynamic_site_switches=sum(int(r['dynamic_graph_site_switches']) for r in e1),e0_dynamic_site_switches=sum(int(r['dynamic_graph_site_switches']) for r in e0),
                optimistic_deadline_impossible=sum(r['optimistic_deadline_impossible']=='True' for r in e1))
    (R/'analysis/environment-value.json').write_text(json.dumps(effect,indent=2)+'\n')
    primary=[c for c in contrasts if c['role']=='primary'];negative=[f"{c['right']}: THR difference {c['difference_pp']:+.2f}pp [{c['ci_low_pp']:+.2f},{c['ci_high_pp']:+.2f}]" for c in contrasts if c['difference_pp']<=0 or c['ci_low_pp']<=0<=c['ci_high_pp']]
    recommendation='Use E1 as an additional main robustness benchmark alongside E0, subject to user approval; preserve original4320study and its claims. Do not replace historical evidence automatically.'
    if effect['e1_reopenings']<=effect['e0_reopenings']:recommendation='Keep E1 supplementary or do not adopt until its incremental temporal value is critically assessed; the present study does not demonstrate the intended reopening increase.'
    package=f'''# USER_DECISION_PACKAGE

**FORMAL_COMPLETE_AWAITING_USER_DECISION** (only after pipeline gate confirms audits).

Main:4032/4032 runs,576paired bases. Prediction degradation:576/576 runs,96separate paired bases. Mechanism:864timed calls,288separate profiles,24additional bases/72inputs. Development candidate-r1:56/56cells; final candidate-r2:56/56new development cells; both retained separately, neither in formal denominators. No physics, review agents, manuscript edits or historical-result replacement.

## Actual findings

{(R/'RESULTS.md').read_text()}

## Temporal value and coverage

E1/E0 method-independent diagnostics use the same proposed geometry/seeds for description, not pooled performance inference. E1ground reopenings={effect['e1_reopenings']}; E0={effect['e0_reopenings']}. Dynamic transition-site switches E1={effect['e1_dynamic_site_switches']},E0={effect['e0_dynamic_site_switches']}. Optimistic deadline-impossible proposed E1bases={effect['optimistic_deadline_impossible']}/576; no sample discarded. Named-route candidate counts examine four declared nominal routes only and do not establish exhaustive viability or unexecuted physical success. Category/scale/deadline/intensity tables and complete actual endpoints remain available.

## Adverse and unresolved findings

{chr(10).join('- '+s for s in negative) if negative else 'All adverse per-base outcomes remain in episode and paired tables even where aggregate differences favor THR.'}

The two-template/public-calendar, charged-feedback, energy-model and HF boundaries are stated in the English material and captions. C0 is a low-risk dynamic control, not a second difficult treatment. Profile components are descriptive exclusive self-time; per-call timings are not independent scenes. No tiny subgroup is promoted to a powered significance study.

## Recommendation and files

{recommendation}

Read RESULTS.md, analysis/methods.csv, contrasts.csv, subgroups.csv, terminations.csv, calls.csv, fees.csv, episodes.csv; mechanism/analysis.json and its complete adverse inputs; figures/CAPTIONS.md and SOURCES.json; independent-statistics-audit.json and raw binding lists. Reproduction commands and immutable source archive are in README.md/freeze.json. Final use in either ICAPS/RAS manuscript remains the user's decision.
'''
    (R/'USER_DECISION_PACKAGE.md').write_text(package)
    # All statuses derived from mandatory artifacts; never complete a merely queued batch.
    required=['main-audit.json','degradation-audit.json','independent-statistics-audit.json']
    assert all(json.loads((R/p).read_text())['status']=='PASSED' for p in required)
    assert mech['status']=='PASSED'
    status=dict(status='FORMAL_COMPLETE_AWAITING_USER_DECISION',main_runs=4032,main_bases=576,
                prediction_runs=576,prediction_bases=96,mechanism_timed_calls=864,mechanism_profiles=288,physics_worlds=0,
                recommendation=recommendation,manuscripts_modified=False,review_agents_invoked=False)
    (R/'STATUS.json').write_text(json.dumps(status,indent=2)+'\n')
    doc=Path('docs/PHASE9.md');s=doc.read_text();s=s.replace('**IMPLEMENTING / PREFORMAL**','**FORMAL_COMPLETE_AWAITING_USER_DECISION**')
    s+='\nCompleted all frozen main/prediction/mechanism cells and deterministic integrity/statistical audits. See `results/phase9-e1-public-v1/USER_DECISION_PACKAGE.md`. Adoption not automatic; all prior findings remain unchanged.\n';doc.write_text(s)
    print(json.dumps(status,indent=2))

if __name__=='__main__':make()
