"""Post-hoc old-data mechanism analysis, plus separately frozen query experiments."""
import csv,json,math,hashlib
from pathlib import Path
from collections import defaultdict
import numpy as np
from scipy.stats import spearmanr

ROOT=Path(__file__).resolve().parent
OLD=Path('results/phase9-e1-public-v1/mechanism')

def csvout(name,rows):
    p=ROOT/name;p.parent.mkdir(parents=True,exist_ok=True)
    cols=list(dict.fromkeys(k for x in rows for k in x))
    with p.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=cols);w.writeheader();w.writerows(rows)

def cumul(x,suffix,name):
    return sum(f['cumulative_s']*1000 for f in x['profile_functions'] if f['file'].endswith(suffix) and f['name']==name)

def cluster_ci(rows,stat,seed=91201):
    groups=defaultdict(list)
    for x in rows:groups[x['base']].append(x)
    ids=sorted(groups);rng=np.random.default_rng(seed)
    vals=[]
    for draw in rng.integers(0,len(ids),(3000,len(ids))):
        vals.append(stat([x for k in draw for x in groups[ids[k]]]))
    return list(map(float,np.percentile(vals,[2.5,97.5])))

def old_analysis():
    timings=[json.loads(p.read_text()) for p in sorted((OLD/'timings').glob('*.json'))]
    profiles={(x['input'],x['method']):x for x in [json.loads(p.read_text()) for p in sorted((OLD/'profiles').glob('*.json'))]}
    grouped=defaultdict(list)
    for x in timings:grouped[x['input'],x['method']].append(x)
    assert len(timings)==864 and len(profiles)==288
    rows=[]
    for i in range(72):
        for family,w,d in [('THR','THR-Full','THR-Direct'),('TD-Astar','TD-Astar-Windows','TD-Astar-Direct')]:
            ws,ds=grouped[i,w],grouped[i,d]
            assert len(ws)==len(ds)==3
            assert len({x['signature_sha256'] for x in ws+ds})==1
            assert all(not x['error'] for x in ws+ds)
            a,b=ws[0],ds[0];wp,dp=profiles[i,w],profiles[i,d]
            aw,bw=a['occupancy_work'],b['occupancy_work'];n=aw['feasibility_calls'];u=aw['window_misses']
            assert n==bw['feasibility_calls'] and n==u+aw['window_hits']
            wt=float(np.median([x['complete_decide_ns']/1e6 for x in ws]));dt=float(np.median([x['complete_decide_ns']/1e6 for x in ds]))
            build=cumul(wp,'/thr_v2/windows.py','_build')
            wc=cumul(wp,'/thr_v2/windows.py','feasible');dc=cumul(dp,'/e1_public/occupancy.py','feasible')
            assert wc+1e-8>=build
            whole=a['signature'].get('whole_path') or {}
            steps=whole.get('steps',[])
            points=sum(len(s['edge'].get('occupancy',[])) for s in steps if 'edge' in s) if 'steps' in whole else None
            row=dict(input=i,base=i//3,prefix_time_s=a['prefix_time_s'],searcher=family,
                expanded=a['signature']['diagnostics']['expanded_states'],queries=n,unique_builds=u,
                hits=aw['window_hits'],reuse=n/u if u else None,hit_fraction=aw['window_hits']/n if n else None,
                direct_ms=dt,windows_ms=wt,gain_ms=dt-wt,speedup=dt/wt,
                faster_repetitions=sum(x['complete_decide_ns']<y['complete_decide_ns'] for x,y in zip(ws,ds)),
                build_timer_median_ms=float(np.median([x['occupancy_work']['build_ms'] for x in ws])),
                direct_forecast_queries=bw['forecast_query_calls'],direct_cached_cell_times=bw['cached_cell_times'],
                window_mask_misses=aw['cell_mask_misses'],window_mask_hits=aw['cell_mask_hits'],
                window_geometry_points=aw['geometry_point_checks'],window_frame_predicates=aw['frame_cell_predicates'],
                general_fallbacks=aw['general_fallbacks'],boundary_fallbacks=aw['boundary_fallbacks'],
                witness_steps=len(steps) if 'steps' in whole else (len(whole['tokens']) if 'tokens' in whole else None),witness_occupancy_points=points,
                profile_direct_feasible_ms=dc,profile_windows_feasible_ms=wc,
                profile_build_inclusive_ms=build,profile_nonbuild_ms=max(0.,wc-build),
                profile_direct_query_inclusive_ms=cumul(dp,'/e1_public/environment.py','query'),
                profile_predicted_gain_ms=dc-wc,
                profile_refresh_ms=None,refresh_reason='Absent: each old decide creates new evaluator under one immutable forecast')
            rows.append(row)
    csvout('existing/paired_features.csv',rows)
    summaries=[];associations=[]
    for name in ('THR','TD-Astar'):
        rs=[r for r in rows if r['searcher']==name]
        cutoff=float(np.percentile([r['expanded'] for r in rs],75))
        for label,subset in [('all',rs),('no_occupancy',[r for r in rs if r['queries']==0]),
                             ('lower_75pct',[r for r in rs if r['expanded']<=cutoff]),
                             ('upper_25pct',[r for r in rs if r['expanded']>cutoff])]:
            if not subset:continue
            summaries.append(dict(searcher=name,group=label,exploratory=True,expanded_q75=cutoff,n_inputs=len(subset),
                n_bases=len({r['base'] for r in subset}),median_queries=float(np.median([r['queries'] for r in subset])),
                median_gain_ms=float(np.median([r['gain_ms'] for r in subset])),
                median_speedup=float(np.median([r['speedup'] for r in subset])),
                speedup_ci=cluster_ci(subset,lambda x:float(np.median([r['speedup'] for r in x]))),
                windows_faster=sum(r['gain_ms']>0 for r in subset),
                all_three_repetitions_faster=sum(r['faster_repetitions']==3 for r in subset)))
        for variable in ('expanded','queries','unique_builds','hits','direct_forecast_queries','window_geometry_points','witness_steps','witness_occupancy_points'):
            available=[r for r in rs if r[variable] is not None]
            if len(available)<3:
                associations.append(dict(searcher=name,predictor=variable,rho=None,ci_low=None,ci_high=None,
                    available_inputs=len(available),role='Not recorded; missing values are not zero'))
                continue
            rho=float(spearmanr([r[variable] for r in available],[math.log(r['speedup']) for r in available])[0])
            interval=cluster_ci(available,lambda x:float(spearmanr([r[variable] for r in x],[math.log(r['speedup']) for r in x])[0]))
            associations.append(dict(searcher=name,predictor=variable,rho=rho,ci_low=interval[0],ci_high=interval[1],
                available_inputs=len(available),
                role='post-hoc association,24base clusters; no causal attribution or primary p value'))
    csvout('existing/groups.csv',summaries);csvout('existing/associations.csv',associations)
    result=dict(status='COMPLETE',role='EXPOSED_POST_HOC_ONLY',inputs=72,independent_bases=24,timed_calls=864,profiles=288,
        groups=summaries,associations=associations,
        limitations=['Q and unique swept-build demand covary with search size; correlations do not isolate causality',
            'Witness occupancy size describes the returned path only, not all examined actions',
            'TD-Astar records action tokens but not their full future swept occupancy; missing witness geometry stays null',
            'Profile outer feasible minus inclusive build is disjoint; nested query/geometry cumulatives are never added',
            'No old refresh event or Direct fallback occurred; no separate cache-hit timer was recorded',
            'Marginal p90 reduction has previously reported clustered intervals spanning zero; no stronger tail claim'])
    (ROOT/'existing/analysis.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(dict(status='EXISTING_ANALYSIS_COMPLETE',groups=summaries),indent=2))
    return result

def new_analysis():
    assert (ROOT/'complete.json').exists()
    freeze=json.loads((ROOT/'freeze.json').read_text())
    raw=[json.loads(p.read_text()) for p in sorted((ROOT/'streams').glob('*.json'))]
    assert len(raw)==1920
    grouped=defaultdict(list)
    for x in raw:grouped[x['workload'],x['method'],x['instrumented']].append(x)
    pair=[];components=[];queryrows=[];calibration={}
    for i,spec in enumerate(freeze['jobs']):
        rd=grouped[i,'Direct',False];rw=grouped[i,'Windows',False]
        assert len(rd)==len(rw)==3
        rd.sort(key=lambda x:x['repetition']);rw.sort(key=lambda x:x['repetition'])
        for a,b in zip(rd,rw):
            if not a['error'] and not b['error']:assert a['answers']==b['answers']
        dc=grouped[i,'Direct',True][0];wc=grouped[i,'Windows',True][0]
        if not dc['error'] and not wc['error']:assert dc['answers']==wc['answers']
        capped=any(x['error'] for x in rd+rw)
        row=dict(workload=i,**spec,direct_ms=float(np.median([r['total_ns']/1e6 for r in rd])),
            windows_ms=float(np.median([r['total_ns']/1e6 for r in rw])),
            capped_repetitions=sum(bool(x['error']) for x in rd+rw),
            complete_pairs=sum(not a['error'] and not b['error'] for a,b in zip(rd,rw)),
            faster_repetitions=sum(a['total_ns']>b['total_ns'] for a,b in zip(rd,rw) if not a['error'] and not b['error']),
            true_answers=sum(a is True for a in dc['answers']),false_answers=sum(a is False for a in dc['answers']),
            unknown_answers=sum(a is None for a in dc['answers']),
            actual_builds=sum(p.get('work',{}).get('window_misses',0) for p in wc['phases']),
            actual_window_hits=sum(p.get('work',{}).get('window_hits',0) for p in wc['phases']),
            general_fallbacks=sum(p.get('work',{}).get('general_fallbacks',0) for p in wc['phases']),
            boundary_fallbacks=sum(p.get('work',{}).get('boundary_fallbacks',0) for p in wc['phases']),
            direct_forecast_queries=sum(p.get('work',{}).get('forecast_query_calls',0) for p in dc['phases']))
        row['gain_ms']=row['direct_ms']-row['windows_ms'];row['speedup']=row['direct_ms']/row['windows_ms']
        pair.append(row)
        for method,x in [('Direct',dc),('Windows',wc)]:
            q=x['query_measurements'];init=sum(p['init_ns'] for p in x['phases'])
            totalq=sum(z['total_ns'] for z in q)
            pieces=dict(initial_init_ms=sum(p['init_ns'] for p in x['phases'] if p['version']==0)/1e6,
                refresh_init_ms=sum(p['init_ns'] for p in x['phases'] if p['version']==1)/1e6,
                initial_build_ms=sum(z['build_ns'] for z in q if z['version']==0)/1e6,
                refresh_build_ms=sum(z['build_ns'] for z in q if z['version']==1)/1e6,
                query_nonbuild_ms=sum(z['nonbuild_ns'] for z in q)/1e6,
                loop_guard_bookkeeping_ms=(x['total_ns']-init-totalq)/1e6)
            if not x['error']:
                assert pieces['loop_guard_bookkeeping_ms']>=0
                assert math.isclose(sum(pieces.values()),x['total_ns']/1e6,abs_tol=1e-8)
            components.append(dict(workload=i,method=method,**spec,error=x['error'],
                                   instrumented_total_ms=x['total_ns']/1e6,**pieces))
            queryrows.extend(dict(workload=i,method=method,**z) for z in q)
        if spec['queries']==8 and spec['unique']==1 and not spec['refresh'] and spec['arithmetic']=='canonical' and not dc['error'] and not wc['error']:
            calibration[spec['base'],spec['family']]=dict(
                Cq_ms=sum(z['total_ns'] for z in dc['query_measurements'])/8e6,
                L_ms=sum(z['nonbuild_ns'] for z in wc['query_measurements'])/8e6,
                B_ms=sum(z['build_ns'] for z in wc['query_measurements'])/1e6,
                init_difference_ms=(sum(p['init_ns'] for p in wc['phases'])-sum(p['init_ns'] for p in dc['phases']))/1e6)
    assert len(calibration)==24
    predictions=[]
    for row in pair:
        if row['arithmetic']!='canonical' or row['capped_repetitions']:continue
        if row['queries']==8 and row['unique']==1 and not row['refresh']:continue
        c=calibration[row['base'],row['family']];phases=2 if row['refresh'] else 1
        gain=row['queries']*(c['Cq_ms']-c['L_ms'])-row['unique']*phases*c['B_ms']-phases*c['init_difference_ms']
        denominator=c['Cq_ms']-c['L_ms']
        predictions.append(dict(workload=row['workload'],**{k:row[k] for k in ('base','family','queries','unique','refresh')},
            predicted_gain_ms=gain,actual_gain_ms=row['gain_ms'],error_ms=gain-row['gain_ms'],
            predicted_sign_correct=(gain>0)==(row['gain_ms']>0),
            nominal_break_even_queries=(row['unique']*phases*c['B_ms']+phases*c['init_difference_ms'])/denominator if denominator>0 else None,
            **c))
    csvout('new/paired_streams.csv',pair);csvout('new/disjoint_costs.csv',components)
    csvout('new/query_measurements.csv',queryrows);csvout('new/heldout_cost_predictions.csv',predictions)
    csvout('new/calibration.csv',[dict(base=b,family=f,**v) for (b,f),v in calibration.items()])
    summary=[]
    groups=defaultdict(list)
    for x in pair:groups[x['family'],x['queries'],x['unique'],x['refresh'],x['arithmetic']].append(x)
    for key,rs in sorted(groups.items()):
        family,n,u,refresh,arithmetic=key
        summary.append(dict(family=family,queries=n,unique=u,refresh=refresh,arithmetic=arithmetic,
            n_exposed_bases=len(rs),median_gain_ms=float(np.median([r['gain_ms'] for r in rs])),
            median_speedup=float(np.median([r['speedup'] for r in rs])),
            gain_q25_ms=float(np.percentile([r['gain_ms'] for r in rs],25)),gain_q75_ms=float(np.percentile([r['gain_ms'] for r in rs],75)),
            workloads_windows_faster=sum(r['gain_ms']>0 for r in rs),
            all_repeats_faster=sum(r['faster_repetitions']==3 for r in rs),
            capped_pairs=sum(r['capped_repetitions']>0 for r in rs)))
    csvout('new/regimes.csv',summary)
    result=dict(status='COMPLETE',source='bounded occupancy-only streams',base_count=8,paired_workloads=len(pair),
        timed_streams=1440,instrumented_streams=480,total_actual_predicate_calls=sum(r['completed_queries'] for r in raw),
        noncap_mismatches=0,capped_streams=sum(x['error']=='WALL_CAP_UNKNOWN' for x in raw),
        unanticipated_errors=[x['error'] for x in raw if x['error'] and x['error']!='WALL_CAP_UNKNOWN'],
        disjoint_cost_reconciled=True,
        model=dict(prediction_workloads=len(predictions),calibration_workloads=24,
            sign_accuracy=float(np.mean([r['predicted_sign_correct'] for r in predictions])),
            mean_absolute_error_ms=float(np.mean([abs(r['error_ms']) for r in predictions])),
            median_absolute_error_ms=float(np.median([abs(r['error_ms']) for r in predictions])),
            caution='Separate instrumented calibration versus uninstrumented target repeats; constant per-query/per-build costs can fail under early rejection, shared masks, heterogeneous edges and forecast changes. No fitted padding.'),
        limits='Eight reused exposed bases; no new independent scene or rescue outcome; descriptive conditional query costs. Input loading and edge construction outside fixed-input timing; not deployment cold start.')
    (ROOT/'new/analysis.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))
    return result

def closed_loop_demand():
    path=Path('results/phase9-e1-public-v1/analysis/calls.csv')
    with path.open() as f:rs=[r for r in csv.DictReader(f) if r['suite']=='main']
    out=[]
    for m in ('THR-Full','THR-Direct','TD-Astar-Windows','TD-Astar-Direct'):
        calls=[r for r in rs if r['method']==m];valid=[r for r in calls if r['occupancy_kind']]
        num=lambda r,k:float(r.get(k) or 0)
        builds=sum(num(r,'occupancy_build_ms') for r in valid) if 'Windows' in m or m=='THR-Full' else None
        out.append(dict(method=m,episodes=576,decide_calls=len(calls),work_recorded_calls=len(valid),missing_work_calls=len(calls)-len(valid),
            feasibility_calls=sum(num(r,'occupancy_feasibility_calls') for r in valid),
            total_complete_decide_ms=sum(float(r['latency_ms']) for r in calls),
            window_build_ms=builds,
            build_fraction_of_all_decide_time=builds/sum(float(r['latency_ms']) for r in calls) if builds is not None else None,
            window_hits=sum(num(r,'occupancy_window_hits') for r in valid) if builds is not None else None,
            window_misses=sum(num(r,'occupancy_window_misses') for r in valid) if builds is not None else None,
            zero_hit_work_calls=sum(num(r,'occupancy_window_hits')==0 for r in valid) if builds is not None else None,
            general_fallbacks=sum(num(r,'occupancy_general_fallbacks') for r in valid) if builds is not None else None,
            boundary_fallbacks=sum(num(r,'occupancy_boundary_fallbacks') for r in valid) if builds is not None else None,
            forecast_query_calls=sum(num(r,'occupancy_forecast_query_calls') for r in valid),
            interpretation='Existing actual closed-loop calls; methods have different later inputs; no paired compute intervention or additive build+decide'))
    csvout('existing/closed_loop_demand.csv',out)
    (ROOT/'existing/closed_loop_demand_source.json').write_text(json.dumps(dict(source=str(path),sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        method='Read original audited call table only; no new formal runner or full raw re-audit'),indent=2)+'\n')
    print(json.dumps(out,indent=2))

if __name__=='__main__':
    import sys
    if '--new' in sys.argv:new_analysis()
    elif '--demand' in sys.argv:closed_loop_demand()
    else:old_analysis()
