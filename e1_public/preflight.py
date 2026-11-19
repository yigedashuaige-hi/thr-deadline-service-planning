"""Method-independent environment, isolation and matched-binary sensitivity gates."""
from pathlib import Path
from dataclasses import asdict
from collections import Counter
import csv,json,hashlib,math,time
from .design import entries,generate
from .environment import Backend
from .occupancy import allowed
from hybrid_benchmark.contracts import Mode
from hybrid_benchmark.benchmark_generator import generate as e0
from hybrid_benchmark._runtime.backend import FastBackend
from hybrid_benchmark.benchmark_structure import physical_delivery_times
from . import ROOT
R=Path(ROOT)

def writecsv(path,rows):
    if not rows:return
    with Path(path).open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)

def runs(flags):
    return sum(v and (i==0 or not flags[i-1]) for i,v in enumerate(flags))

def description(o,graph):
    f=o.forecast
    cells=sorted({int(site.center.y/f.layout.cell_m)*f.layout.nx+int(site.center.x/f.layout.cell_m) for site in f.layout.transition_sites})
    # Whole issued grid, not a route chosen by any planner. Also keep all graph-site cells.
    allcells=range(f.layout.nx*f.layout.ny)
    windows=changes=restores=closed=sitechanges=airwindows=0;active=0
    for i in allcells:
        # Conjunction of raw-frame predicates equals the adjacent-channel max
        # predicate for threshold tests, including nonmonotone changes.
        raw=[]
        for frame in f.frames:
            h=frame[i]
            ground=h.fire<f.ground_fire_limit and h.collapse_probability<f.collapse_limit and getattr(h,'road_probability',0.)<.5
            air=h.fire<f.air_fire_limit and h.smoke<f.air_smoke_limit and getattr(h,'airspace_probability',0.)<.5
            site=h.fire<f.landing_fire_limit and h.collapse_probability<f.collapse_limit and getattr(h,'road_probability',0.)<.5 and getattr(h,'site_probability',0.)<.5
            raw.append((ground,air,site))
        gs=[a[0] and b[0] for a,b in zip(raw,raw[1:]+raw[-1:])]
        aa=[a[1] and b[1] for a,b in zip(raw,raw[1:]+raw[-1:])]
        ss=[a[2] and b[2] for a,b in zip(raw,raw[1:]+raw[-1:])]
        if not all(gs) or not all(aa) or not all(ss):active+=1
        windows+=runs(gs);airwindows+=runs(aa)
        changes+=sum(a!=b for a,b in zip(gs,gs[1:]))
        restores+=sum(not a and b for a,b in zip(gs,gs[1:]))
        closed+=sum(not a for a in gs)
        if i in cells:sitechanges+=sum(a!=b for a,b in zip(ss,ss[1:]))
    return dict(ground_safe_runs=windows,air_safe_runs=airwindows,ground_switches=changes,ground_reopenings=restores,
                closed_ground_cell_frames=closed,dynamic_graph_site_switches=sitechanges,affected_cells=active,
                grid_cells=f.layout.nx*f.layout.ny,frames=len(f.frames),ground_safe_runs_per_cell=windows/(f.layout.nx*f.layout.ny))


def public_candidates(o,g):
    from planners.thr.model import ExecutionEstimate,ForecastOccupancy
    from .occupancy import Direct
    from hybrid_benchmark.geometry import transition_site_feasible
    model=ExecutionEstimate(o,g.graph)
    evaluator=Direct(o) if hasattr(o.forecast.frames[0][0],'road_probability') else ForecastOccupancy(o)
    paths=(*g.ground_routes,('start','fork','merge','goal'))
    counts={'named_ground_candidate':0,'named_hybrid_candidate':0}
    for hybrid in (False,True):
        for path in paths:
            mode=Mode.GROUND;t=o.sim_time;cost=0.;legal=True
            for a,b in zip(path,path[1:]):
                if hybrid and a=='fork':
                    tr=next(e for e in model.edges(a,mode) if e.kind=='TAKEOFF')
                    if evaluator.feasible(tr,t) is not True:legal=False;break
                    t+=tr.duration_s;cost+=tr.energy_j;mode=Mode.AIR
                if hybrid and a=='merge':
                    tr=next(e for e in model.edges(a,mode) if e.kind=='LAND')
                    if evaluator.feasible(tr,t) is not True:legal=False;break
                    t+=tr.duration_s;cost+=tr.energy_j;mode=Mode.GROUND
                edge=next(e for e in model.edges(a,mode) if e.kind=='MOVE' and e.target==b)
                if evaluator.feasible(edge,t) is not True:legal=False;break
                t+=edge.duration_s;cost+=edge.energy_j
            if legal:
                service=model.edges('goal',Mode.GROUND)[0]
                legal=evaluator.feasible(service,t) is True
                t+=service.duration_s;cost+=service.energy_j
            if legal and t<=o.mission.deadline_s+1e-7 and cost<=o.robot.energy_remaining_j-model.cap.energy_reserve_j+1e-7:
                counts['named_hybrid_candidate' if hybrid else 'named_ground_candidate']+=1
    # Only four predefined public nominal candidates, not exhaustive viability.
    return counts

def environment(suite='development'):
    rows=[];fingerprints=[];t=time.perf_counter()
    for x in entries(suite):
        g=generate(x);b=Backend(g.scenario);o=b.observe()
        base=dict(index=x.index,category=x.category,topology=x.entry.topology,scale=x.entry.scale,
                  deadline_window=x.entry.mission_window,intensity=x.intensity,deadline_s=o.mission.deadline_s)
        # Optimistic physical lower bounds ignore ALL hazards; no performance-based selection.
        bounds=physical_delivery_times(g.graph,g.scenario.layout,g.scenario.robot,g.scenario.mission)
        for version,obs in [('E1',o),('E0',FastBackend(e0(x.entry).scenario).observe())]:
            rows.append(dict(base,environment=version,**description(obs,g.graph),**public_candidates(obs,g),
                optimistic_deadline_impossible=bounds['hybrid_min_s']>o.mission.deadline_s,
                optimistic_energy_lower_j=g.scenario.mission.start.distance(g.scenario.mission.delivery_target)*min(g.scenario.robot.ground_power_w/g.scenario.robot.ground_speed_mps,g.scenario.robot.air_power_w/g.scenario.robot.air_speed_mps)+g.scenario.mission.delivery_hold_s*g.scenario.robot.ground_power_w,
                **{'lower_'+k:v for k,v in bounds.items()}))
        fingerprints.append(dict(index=x.index,scenario=hashlib.sha256(json.dumps(asdict(g.scenario),sort_keys=True).encode()).hexdigest(),
                                 graph=hashlib.sha256(json.dumps(asdict(g.graph),sort_keys=True).encode()).hexdigest(),initial_forecast=o.forecast.forecast_id))
        if x.index%24==0:print('environment',suite,x.index,round(time.perf_counter()-t,1),flush=True)
    writecsv(R/f'environment-{suite}.csv',rows)
    (R/f'fingerprints-{suite}.json').write_text(json.dumps(fingerprints,indent=2)+'\n')
    print('environment complete',suite,len(rows),time.perf_counter()-t,flush=True)
    return rows


def independence():
    old=set();count=0
    for p in Path('results').rglob('manifest.json'):
        if R in p.parents:continue
        try:m=json.loads(p.read_text())
        except (OSError,ValueError):continue
        count+=1
        for owner in (m.get('registry_entry',{}),m.get('config',{}),m):
            if isinstance(owner,dict):
                seeds=owner.get('seeds',{})
                if isinstance(seeds,dict):old.update(v for v in seeds.values() if type(v)==int)
    new=[v for suite in ('main','degradation','mechanism','development','development-v2') for x in entries(suite) for v in asdict(x.entry.seeds).values()]
    assert len(new)==len(set(new)) and not set(new)&old
    return dict(status='PASSED',historical_manifest_count=count,new_unique_seed_streams=len(new),overlap=0)


def sensitivity():
    import numpy as np
    from scipy.stats import binom
    n=576;alpha=.05/3
    def power(n,win,loss):
        q=win+loss;p=win/q if q else .5
        value=0.
        for m in range(n+1):
            pm=binom.pmf(m,n,q)
            if pm<1e-14:continue
            k=np.arange(m+1)
            reject=np.minimum(1.,2*binom.cdf(np.minimum(k,m-k),m,.5))<=alpha
            value+=float(pm*np.sum(binom.pmf(k,m,p)*reject))
        return value
    rows=[]
    for q in (.1,.2,.3,.5):
        lo,hi=0.,q
        for _ in range(24):
            d=(lo+hi)/2
            if power(n,(q+d)/2,(q-d)/2)>=.8:hi=d
            else:lo=d
        rows.append(dict(n=n,discordance=q,alpha=alpha,power=.8,mde_pp=hi*100))
    result=dict(status='DESIGN_SENSITIVITY_NOT_OBSERVED_POWER',primary_n=576,per_primary_alpha=alpha,
                assumed_discordance='sensitivity range, not estimated on E1 performance',mde=rows,
                decision='retain576 bases; report uncertainty; no guarantee of80%power for small effects',
                secondary_n=96,secondary='descriptive; no extra primary tests')
    (R/'power-sensitivity.json').write_text(json.dumps(result,indent=2)+'\n')
    return result

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('action',choices=('environment','independence','power'));p.add_argument('--suite',default='development');a=p.parse_args()
    if a.action=='environment':environment(a.suite)
    elif a.action=='power':print(json.dumps(sensitivity(),indent=2))
    else:(R/'independence.json').write_text(json.dumps(independence(),indent=2)+'\n')
