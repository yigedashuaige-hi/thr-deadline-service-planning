"""Frozen descriptive/primary analysis; independent raw audit is a separate module."""
from pathlib import Path
from collections import Counter,defaultdict
import json,csv,math
import numpy as np
from scipy.stats import binomtest,norm
from . import ROOT,ID
from .methods import METHODS
from .runner import jobs
from .design import entries
R=Path(ROOT)

def csvout(path,rows):
    if not rows:return
    keys=list(dict.fromkeys(k for r in rows for k in r))
    with Path(path).open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=keys);w.writeheader();w.writerows(rows)

def load(suite):
    root=R/suite
    assert json.loads((root/'complete.json').read_text())['completed']==len(jobs(suite))
    result=[]
    for i,job in enumerate(jobs(suite)):
        p=root/f'{i:04d}';s=json.loads((p/'summary.json').read_text());resources=json.loads((p/'resources.json').read_text())
        x=entries(suite)[job['base']]
        result.append(dict(index=i,base=x.index,suite=suite,category=x.category,topology=x.entry.topology,scale=x.entry.scale,
            deadline_window=x.entry.mission_window,intensity=x.intensity,method=job['method'],regime=job['regime'],
            success=int(s['delivery_before_deadline_success']),delivery_time_s=s['delivery_time_s'],sim_time=s['sim_time'],
            deadline_s=s['deadline_s'],termination=s['termination'],reason=s['termination_reason'],
            planning_total_ms=s['planning_latency_total_ms'],planning_max_ms=s['planning_latency_max_ms'],planning_calls=s['planning_calls'],
            paid_s=s['total_paid_fee_ns']/1e9,energy_j=s['energy_used_j'],exposure_s=s['hazard_exposure_s'],
            ground_distance_m=s['ground_distance_m'],air_distance_m=s['air_distance_m'],transition_distance_m=s['transition_distance_m'],
            transitions=s['completed_mode_transitions'],transition_attempts=s['transition_attempts'],
            rss_mib=resources['whole_process_peak_rss_kib']/1024,episode_wall_s=resources['episode_wall_s'],
            expanded=sum(w.get('expanded_states') or 0 for w in s['planning_work']),
            missing_expanded=sum(w.get('expanded_states') is None for w in s['planning_work']),
            state_cap=int(job['method']!='BM-MCTS-style' and any(w.get('budget_exhausted') and (w.get('expanded_states') or 0)>=3000 for w in s['planning_work'])),
            wall_cap=int('wall_time_cap' in s['termination_reason'] or any(w.get('budget_exhausted') and (w.get('expanded_states') is None or (job['method']=='BM-MCTS-style' and (w.get('simulations') or 0)<256)) for w in s['planning_work'])),_latency=s['planning_latency_ms'],_path=str(p)))
    return result

def wilson(k,n):
    z=norm.ppf(.975);p=k/n;den=1+z*z/n
    center=(p+z*z/(2*n))/den;half=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/den
    return center-half,center+half

def paired(left,right,strata=None,draws=10000):
    assert len(left)==len(right)
    a=np.asarray(left,dtype=int);b=np.asarray(right,dtype=int);d=a-b;n=len(a)
    both=int(np.sum((a==1)&(b==1)));only=int(np.sum(d==1));other=int(np.sum(d==-1));neither=n-both-only-other
    rng=np.random.default_rng(91427);boot=np.zeros(draws)
    strata=[0]*n if strata is None else strata
    groups=defaultdict(list)
    for i,s in enumerate(strata):groups[s].append(i)
    for group in groups.values():
        ix=np.asarray(group);samples=rng.integers(0,len(ix),size=(draws,len(ix)))
        boot+=d[ix][samples].sum(axis=1)
    ci=np.percentile(boot/n*100,[2.5,97.5])
    return dict(n=n,both_success=both,left_only=only,right_only=other,neither=neither,difference_pp=float(d.mean()*100),
                ci_low_pp=float(ci[0]),ci_high_pp=float(ci[1]),exact_mcnemar_p=float(binomtest(only,only+other,.5).pvalue) if only+other else 1.)

def holm(ps):
    out=[0.]*len(ps);last=0.
    for rank,i in enumerate(sorted(range(len(ps)),key=lambda i:ps[i])):
        last=max(last,min(1.,ps[i]*(len(ps)-rank)));out[i]=last
    return out

def analyze():
    out=R/'analysis';out.mkdir(exist_ok=True)
    main=load('main');secondary=load('degradation')
    csvout(out/'episodes.csv',[{k:v for k,v in r.items() if not k.startswith('_')} for r in main+secondary])
    groups=defaultdict(list)
    for r in main+secondary:groups[(r['suite'],r['regime'],r['method'])].append(r)
    metrics=[];termination=[];fees=[];calls=[];subgroups=[]
    for (suite,regime,method),rs in groups.items():
        lat=np.asarray([v for r in rs for v in r['_latency']]);n=len(rs);k=sum(r['success'] for r in rs);low,high=wilson(k,n)
        row=dict(suite=suite,regime=regime,method=method,n=n,delivered=k,rate=k/n,ci_low=low,ci_high=high,
                 decide_p50_ms=float(np.percentile(lat,50)) if len(lat) else None,decide_p90_ms=float(np.percentile(lat,90)) if len(lat) else None,
                 decide_max_ms=float(max(lat)) if len(lat) else None,state_cap_episodes=sum(r['state_cap'] for r in rs),
                 wall_cap_episodes=sum(r['wall_cap'] for r in rs),unknown=sum(r['termination']=='UNKNOWN' for r in rs))
        for field in ('planning_total_ms','paid_s','energy_j','exposure_s','rss_mib','expanded','ground_distance_m','air_distance_m','transitions'):
            row[field+'_mean']=float(np.mean([r[field] for r in rs]));row[field+'_p90']=float(np.percentile([r[field] for r in rs],90))
        row['missing_expanded_calls']=sum(r['missing_expanded'] for r in rs);metrics.append(row)
        for reason,c in Counter(r['reason'] for r in rs).items():termination.append(dict(suite=suite,regime=regime,method=method,reason=reason,count=c))
        for r in rs:
            summary=json.loads((Path(r['_path'])/'summary.json').read_text())
            for f in summary['fee_events']:fees.append(dict(suite=suite,regime=regime,method=method,base=r['base'],**f))
            for i,(t,w) in enumerate(zip(summary['planning_latency_ms'],summary['planning_work'])):
                calls.append(dict(suite=suite,regime=regime,method=method,base=r['base'],call=i,latency_ms=t,expanded=w.get('expanded_states'),
                                  simulations=w.get('simulations'),budget_exhausted=w.get('budget_exhausted'),rollout_steps=w.get('rollout_steps'),unique_mode_sequences=w.get('unique_mode_sequences'),occupancy_kind=w.get('occupancy_work',{}).get('kind'),
                                  **{'occupancy_'+k:v for k,v in w.get('occupancy_work',{}).items() if k!='kind'}))
        for factor in ('category','topology','scale','intensity','deadline_window'):
            for value in sorted({r[factor] for r in rs}):
                subset=[r for r in rs if r[factor]==value]
                subgroups.append(dict(suite=suite,regime=regime,method=method,factor=factor,value=value,n=len(subset),delivered=sum(r['success'] for r in subset)))
    contrasts=[];by={(r['base'],r['method']):r for r in main}
    strata=[(e.category,e.entry.topology,e.entry.mission_window,e.entry.scale,e.intensity) for e in entries('main')]
    primaries=('Forward','TD-Astar-Windows','Ground-only-THR')
    for m in METHODS[1:]:
        a=[by[i,'THR-Full'] for i in range(576)];b=[by[i,m] for i in range(576)]
        c=dict(suite='main',left='THR-Full',right=m,role='primary' if m in primaries else 'descriptive',
               **paired([r['success'] for r in a],[r['success'] for r in b],strata))
        joint=[(x,y) for x,y in zip(a,b) if x['success'] and y['success']]
        c['joint_success_n']=len(joint);c['joint_delivery_left_minus_right_s']=float(np.mean([x['delivery_time_s']-y['delivery_time_s'] for x,y in joint])) if joint else None
        contrasts.append(c)
    primary=[c for c in contrasts if c['role']=='primary']
    for c,p in zip(primary,holm([c['exact_mcnemar_p'] for c in primary])):c['holm_p']=p
    # Per-method information degradation, paired by exogenous base, independently labelled.
    for m in ('THR-Full','TD-Astar-Windows','BM-MCTS-style'):
        by2={(r['base'],r['regime']):r for r in secondary if r['method']==m}
        a=[by2[i,'default'] for i in range(96)];b=[by2[i,'degraded'] for i in range(96)]
        contrasts.append(dict(suite='degradation',left=m+'/default',right=m+'/degraded',role='descriptive',
                               **paired([r['success'] for r in a],[r['success'] for r in b])))
    for name,rows in [('methods',metrics),('contrasts',contrasts),('terminations',termination),('fees',fees),('calls',calls),('subgroups',subgroups)]:csvout(out/(name+'.csv'),rows)
    report=dict(study=ID,main_episodes=len(main),main_bases=576,secondary_episodes=len(secondary),secondary_bases=96,methods=metrics,contrasts=contrasts)
    (out/'statistics.json').write_text(json.dumps(report,indent=2)+'\n')
    lines=['# Phase9 E1 results','', 'Formal analysis; user adoption pending. Original Phase8C/TD-A* evidence is separate.','',
           '|Study|Regime|Method|Delivery|Decide p90 ms|State-cap episodes|UNKNOWN|','|---|---|---|---:|---:|---:|---:|']
    for r in metrics:lines.append(f"|{r['suite']}|{r['regime']}|{r['method']}|{r['delivered']}/{r['n']}|{r['decide_p90_ms']:.3f}|{r['state_cap_episodes']}|{r['unknown']}|")
    lines+=['','|Comparison|Role|Left-only/right-only|Difference pp [pointwise95% CI]|Holm p|','|---|---|---:|---|---|']
    for r in contrasts:lines.append(f"|{r['left']} − {r['right']}|{r['role']}|{r['left_only']}/{r['right_only']}|{r['difference_pp']:+.2f} [{r['ci_low_pp']:+.2f},{r['ci_high_pp']:+.2f}]|{r.get('holm_p','descriptive')}|")
    lines+=['','All failures retained. Wilson marginal and pointwise stratified paired intervals differ. Only three registered main contrasts have Holm-adjusted p values. Non-significance does not prove equivalence. Subgroups are descriptive. Computation-charged feedback can change future inputs/execution random keys; closed-loop differences are not pure search effects. Energy is a phase-power proxy; no HF/real-robot claim.']
    (R/'RESULTS.md').write_text('\n'.join(lines)+'\n')
    return report

if __name__=='__main__':analyze()
