"""Supplemental independent descriptive work/latency reconstruction, no planning."""
from collections import Counter
import gzip
import json
import pickle
from pathlib import Path
from .phase8b_codex3_audit import OUT,P77,PRIMARY,SECONDARY,TERMS,read,save,describe,quantile,check,close
from .phase8b_codex3_materials import semantic,equal


def audit():
    rows=[r for r in read(OUT/'audited_rows.json') if r['phase']=='7.7'];source=read(P77/'analysis.json');checks=0
    for r in rows:
        es=[json.loads(line) for line in (Path(r['path'])/'events.jsonl').read_text().splitlines()]
        dur={e['payload']['segment_id']:e['payload']['end_time']-e['payload']['start_time'] for e in es if e['event_type']=='execution_result'}
        typical=quantile([v for v in dur.values() if v>0],.5)
        r['latency_to_slack']=[];r['latency_to_macro']=[]
        r['latency_to_typical_macro']=[t/1000/typical for t in r['planning_latency_ms']] if typical else []
        for t,d,work in zip(r['planning_latency_ms'],r['decisions'],r['resources']):
            if work['deadline_slack_s']>0:r['latency_to_slack'].append(t/1000/work['deadline_slack_s'])
            duration=dur.get(d['macro']['segment_id'],0) if d['macro'] else 0
            if duration>0:r['latency_to_macro'].append(t/1000/duration)
            if r['method'].startswith('thr_v2'):
                check(work['unique_bellman_states_reported']==d['diagnostics']['expanded_states'],'resource/decision Bellman counter')
                checks+=1
    def distribution(values):
        values=list(values);return dict(describe(values),p90=quantile(values,.9))
    def verify(rs,original,label):
        nonlocal checks
        n=len(rs);work=[w for r in rs for w in r['planning_work']];resource=[w for r in rs for w in r['resources']]
        sem=dict(Counter(semantic(r) for r in rs))
        out=dict(n=n,successes=sum(r[PRIMARY] for r in rs),success_estimate=sum(r[PRIMARY] for r in rs)/n,
            terminations={t:sum(r['termination']==t for r in rs) for t in TERMS},reasons=dict(Counter(r['termination_reason'] for r in rs)),
            secondary={f:(distribution(r[f] for r in rs) if f.startswith('planning_latency') else describe(r[f] for r in rs)) for f in SECONDARY},
            delivery_success_conditioned={f:describe(r[f] for r in rs if r[PRIMARY]) for f in ('delivery_time_s','lateness_s')},
            planning_latency_per_call_ms=distribution(t for r in rs for t in r['planning_latency_ms']),
            search_work={f:describe(w[f] for w in work if w[f] is not None) for f in ('expanded_states','simulations','rollout_steps','unique_mode_sequences')},
            cap_calls=sum(r['cap_calls'] for r in rs),budget_exhausted_calls=sum(w['budget_exhausted'] for w in work),
            wall_cap_unknowns=sum(r['termination_reason']=='planning_wall_time_cap' for r in rs),
            semantic_categories=sem,semantic_rates={k:v/n for k,v in sem.items()},
            independent_bases=len({r['base_id'] for r in rs}),
            decision_counts=dict(Counter(d['status'] for r in rs for d in r['decisions'])),
            decision_reasons=dict(Counter(d['reason'] for r in rs for d in r['decisions'])),
            resource_observations={f:distribution(x[f] for x in resource if x.get(f) is not None) for f in ('unique_bellman_states_reported','window_cache_entries','cell_mask_entries','point_cache_entries','shallow_cache_bytes')},
            state_budget_utilization=distribution(x['unique_bellman_states_reported']/x['state_budget'] for x in resource if x.get('unique_bellman_states_reported') is not None),
            window_work_totals=dict(sum((Counter(x.get('window_work',{})) for x in resource),Counter())))
        for f in ('latency_to_slack','latency_to_macro','latency_to_typical_macro'):out[f]=distribution(v for r in rs for v in r[f])
        for name,count in [('cap_episodes',sum(r['cap_calls']>0 for r in rs)),('unknown',sum(r['unknown'] for r in rs)),
                ('first_solution',sum(r['decisions'][0]['status']=='ACTION' for r in rs)),('any_solution',sum(any(d['status']=='ACTION' for d in r['decisions']) for r in rs)),
                ('air_use',sum(r['air_distance_m']>0 for r in rs)),('ground_use',sum(r['ground_distance_m']>0 for r in rs))]:
            out[name]=dict(count=count,n=n,rate=count/n)
        for k,v in out.items():
            check(equal(v,original[k]),f'independent resource summary {label}/{k}');checks+=1
        return out
    results={}
    for suite in ('budget','regime'):
        pool=[r for r in rows if r['suite']==suite]
        results[suite]={m:verify([r for r in pool if r['method']==m],v,f'{suite}/{m}') for m,v in source[suite].items()}
        for axis,groups in source['breakdown'][suite].items():
            for value,methods in groups.items():
                for method,v in methods.items():verify([r for r in pool if r['method']==method and str(r[axis])==value],v,f'{suite}/{axis}/{value}/{method}')
    for key,cell in source['regime_cells'].items():
        d,h=key.split('-h');d=float(d[1:]);h=float(h)
        pool=[r for r in rows if r['suite']=='regime' and r['deadline_factor']==d and r['hazard_factor']==h]
        for method,v in cell['methods'].items():verify([r for r in pool if r['method']==method],v,f'{key}/{method}')
        for family,methods in cell['families'].items():
            for method,v in methods.items():verify([r for r in pool if r['method']==method and r['family']==family],v,f'{key}/{family}/{method}')
    migrations=[];lookup={(r['instance_id'],r['method']):r for r in rows if r['suite']=='budget'}
    for migration in source['state_migrations']:
        low,high=migration['low'],migration['high'];cases=[]
        for lowrow in [r for r in rows if r['suite']=='budget' and r['method']==f'thr_v2_s{low}' and r['termination_reason']=='state_limit_reached']:
            highrow=lookup[lowrow['instance_id'],f'thr_v2_s{high}']
            calls=[]
            for row in (lowrow,highrow):
                with gzip.open(Path(row['path'])/'public_inputs.pkl.gz','rb') as stream:calls.append(pickle.load(stream))
            index=len(calls[0])-1;same=index<len(calls[1]) and calls[0][index]==calls[1][index]
            cut={k:highrow['decisions'][index][k] for k in ('status','reason')} if same else None
            cases.append(dict(instance_id=lowrow['instance_id'],family=lowrow['family'],topology=lowrow['topology'],scale=lowrow['scale'],
                destination=semantic(highrow),reason=highrow['termination_reason'],source_unknown_call=index,source_unknown_sim_time=calls[0][-1][0].sim_time,
                same_public_unknown_input_observed=same,higher_decision_at_unknown_input=cut,
                higher_any_solution=any(d['status']=='ACTION' for d in highrow['decisions']),higher_planning_calls=highrow['planning_calls']))
        derived=dict(low=low,high=high,n=len(cases),destinations=dict(Counter(c['destination'] for c in cases)),cases=cases)
        check(equal(derived,migration),'state-budget migration raw reconstruction');checks+=1;migrations.append(derived)
    save('resource_checks.json',dict(status='MATCH',summary_field_groups=checks,all_overall_breakdown_and_regime_descriptive_resources_checked=True,
        confidence_intervals='audited separately in statistics.json; no subgroup CI claim added here',results=results,state_migrations=migrations,
        shallow_memory_limit='container size proxy only, not full memo/RSS',new_planner_calls=0,new_physics_worlds=0))
    print(f'Independent resource/semantic field-group checks {checks}: MATCH')

if __name__=='__main__':audit()
