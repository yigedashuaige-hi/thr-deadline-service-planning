"""Independent raw/statistical reparse. Does not import analysis.py or rerun planners."""
from pathlib import Path
from collections import Counter,defaultdict
import gzip,json,math,hashlib,pickle,lzma,csv
from dataclasses import asdict
from . import ROOT
from .runner import jobs,sources,check,digest
from .methods import METHODS
from .design import entries
R=Path(ROOT)

def audit_suite(suite,partial_n=None):
    root=R/suite;batch=json.loads((root/'batch.json').read_text());planned=jobs(suite)
    assert batch['jobs']==json.loads(json.dumps(planned))
    if partial_n is None:
        finished=json.loads((root/'complete.json').read_text());assert finished['completed']==len(planned)
    else:
        assert (root/'stopped.json').exists() and not (root/'complete.json').exists()
        planned=planned[:partial_n]
    ledger=[json.loads(s) for s in (root/'ledger.jsonl').read_text().splitlines()]
    assert len(ledger)==2*len(planned)
    initial={};common={};decisions=fees=traces=failures=successes=0;bindings=[];paidtotal=0
    for i,job in enumerate(planned):
        a,b=ledger[2*i:2*i+2]
        assert a['event']=='STARTED' and b['event']=='CLOSED' and a['index']==b['index']==i and b['returncode']==0
        assert a['job']==json.loads(json.dumps(job))
        p=root/f'{i:04d}';s=json.loads((p/'summary.json').read_text());m=json.loads((p/'manifest.json').read_text())
        assert m['study']=='phase9-e1-public-v1' and m['benchmark']=='e1-public-dynamic-hazard-v1'
        assert m['condition']==job['method'] and m['prediction_regime']==job['regime']
        assert m['charged'] and m['clock_contract']=='cc-fast-control-wall-v1'
        assert m['registry_entry']==json.loads(json.dumps(job['entry']))
        snapshot=(m['config'],m['route_graph']);key=(job['base'],job['regime'])
        if key in common:assert common[key]==snapshot
        common[key]=snapshot
        with gzip.open(p/'events.jsonl.gz','rt') as stream:events=[json.loads(line) for line in stream]
        assert events and events[-1]['event_type']=='episode_end'
        assert events[-1]['payload']==s
        assert [e['sequence'] for e in events]==list(range(len(events)))
        assert all(b['sim_time']>=a['sim_time']-1e-8 for a,b in zip(events,events[1:]))
        init=next(e['payload'] for e in events if e['event_type']=='initial_observation')
        if key in initial:assert initial[key]==init
        initial[key]=init
        f=[e['payload'] for e in events if e['event_type']=='fee'];d=[e for e in events if e['event_type']=='planner_decision'];actual=[e['payload'] for e in events if e['event_type']=='execution_result']
        assert f==s['fee_events']
        assert len(d)==s['planning_calls']==len(s['planning_latency_ms'])==len(s['planning_work'])
        assert len(actual)==s['macro_count']
        byindex={x['index']:x for x in f if x['category']=='PLANNING'}
        for j,ms in enumerate(s['planning_latency_ms']):assert abs(byindex[j]['measured_ns']/1e6-ms)<1e-9
        assert set(x['category'] for x in f)<= {'PREPARATION','FORECAST_ACCESS','PLANNING','DISPATCH'}
        assert sum(x['measured_ns'] for x in f)==sum(x['paid_ns'] for x in f)==s['total_paid_fee_ns']==s['total_measured_fee_ns']
        paidtotal+=s['total_paid_fee_ns']
        for x in f:
            assert type(x['measured_ns']) is int and x['paid_ns']==x['measured_ns']>=0
            assert abs(x['end']-x['start']-x['paid_ns']/1e9)<2e-8
        actualenergy=sum(r['energy_used_j'] for r in actual)+sum(x['energy_j'] for x in f)
        assert abs(actualenergy-s['energy_used_j'])<1e-6
        observed_delivery=[r['delivery_time'] for r in actual if r['delivery_time'] is not None]
        if s['delivery_before_deadline_success']:
            successes+=1
            assert s['termination']=='DELIVERY_SUCCESS' and s['delivery_time_s'] is not None
            assert observed_delivery and abs(observed_delivery[-1]-s['delivery_time_s'])<1e-9
            assert s['delivery_time_s']<=s['deadline_s']+1e-8
            hold=0.;confirmed=None;target=m['config']['mission']['delivery_target'];radius=m['config']['mission']['delivery_radius_m'];required=m['config']['mission']['delivery_hold_s']
            for r in actual:
                samples=r['actual_mode_trace']
                for aa,bb in zip(samples,samples[1:]):
                    dt=bb['sim_time']-aa['sim_time']
                    if dt<=0:continue
                    pa,pb=aa['pose'],bb['pose']
                    distance=lambda a,b:math.sqrt(sum((a[k]-b[k])**2 for k in ('x','y','z')))
                    good=(bb['mode']=='GROUND' and aa['speed_mps']<=1e-8 and bb['speed_mps']<=1e-8 and distance(pa,pb)<=1e-8 and distance(pb,target)<=radius)
                    hold=hold+dt if good else 0.
                    if confirmed is None and hold>=required-1e-8:confirmed=bb['sim_time']
            assert confirmed is not None and abs(confirmed-s['delivery_time_s'])<1e-7
        else:
            failures+=1
            assert s['termination']!='DELIVERY_SUCCESS'
        with lzma.open(p/'public_inputs.pkl.xz','rb') as stream:inputs=pickle.load(stream)
        assert len(inputs)==len(d)
        assert all(not hasattr(o,'_hazard') and not hasattr(o,'seeds') and not hasattr(o.forecast,'_seed') for o in inputs)
        for o,e in zip(inputs,d):
            assert o.sim_time<=e['sim_time']+1e-8
            assert o.forecast.issue_time<=o.sim_time+1e-7
        with gzip.open(p/'realized_hazard_events.json.gz','rt') as stream:h=json.load(stream)
        collapsed=set();lasttick=0
        for tick,cell,fire,smoke,road,air,site,collapse in h['events']:
            assert tick>=lasttick;lasttick=tick
            assert 0<=fire<=1 and 0<=smoke<=1
            if cell in collapsed:assert collapse
            if collapse:collapsed.add(cell)
        decisions+=len(d);fees+=len(f);traces+=sum(len(r['actual_mode_trace']) for r in actual)
        bindings.extend((str(q),digest(q)) for q in p.iterdir() if q.is_file())
    assert len(list(root.glob('*/summary.json')))==len(planned)
    out=dict(status='PASSED',suite=suite,cells=len(planned),successes=successes,failures=failures,
             decisions=decisions,fee_events=fees,actual_trace_samples=traces,paid_ns=paidtotal,
             all_failures_retained=True,original_clock_and_service_reconciled=True)
    suffix='-partial' if partial_n is not None else ''
    (R/f'{suite}{suffix}-audit.json').write_text(json.dumps(out,indent=2)+'\n')
    (R/f'{suite}{suffix}-raw-bindings.json').write_text(json.dumps(dict(bindings),indent=2)+'\n')
    return out


def audit_r2_composite():
    a=audit_suite('development-v2',32);b=audit_suite('development-v2b')
    first=jobs('development-v2')[:32];second=jobs('development-v2b')
    assert first+second==jobs('development-v2') and len(first+second)==56
    assert len({(j['base'],j['method'],j['regime']) for j in first+second})==56
    shared={}
    for stage,subset in [('development-v2',first),('development-v2b',second)]:
        for i,job in enumerate(subset):
            p=R/stage/f'{i:04d}'
            manifest=json.loads((p/'manifest.json').read_text())
            with gzip.open(p/'events.jsonl.gz','rt') as stream:
                init=next(json.loads(line)['payload'] for line in stream if json.loads(line)['event_type']=='initial_observation')
            signature=(manifest['config'],manifest['route_graph'],init)
            if job['base'] in shared:assert shared[job['base']]==signature
            shared[job['base']]=signature
    report=dict(status='PASSED',candidate='preformal-r2',cells=56,stages=[a,b],
        original_batch_stopped_record_preserved=True,unstarted_only_continuation=True,no_cell_repeated=True,
        all_failures_retained=True,original_clock_and_service_reconciled=True)
    (R/'development-v2-audit.json').write_text(json.dumps(report,indent=2)+'\n')
    return report


def independent_statistics():
    import numpy as np
    out=R/'analysis';report=json.loads((out/'statistics.json').read_text())
    # Independent inputs directly from frozen raw, not writer's episode CSV.
    raw={}
    for suite in ('main','degradation'):
        for i,job in enumerate(jobs(suite)):
            s=json.loads((R/suite/f'{i:04d}'/'summary.json').read_text());raw[suite,job['base'],job['method'],job['regime']]=s
    checks=[]
    for c in report['contrasts']:
        if c['suite']=='main':
            n=576;a=[raw['main',i,c['left'],'default']['delivery_before_deadline_success'] for i in range(n)];b=[raw['main',i,c['right'],'default']['delivery_before_deadline_success'] for i in range(n)]
            strata=[(x.category,x.entry.topology,x.entry.mission_window,x.entry.scale,x.intensity) for x in entries('main')]
        else:
            n=96;m=c['left'].split('/')[0];a=[raw['degradation',i,m,'default']['delivery_before_deadline_success'] for i in range(n)];b=[raw['degradation',i,m,'degraded']['delivery_before_deadline_success'] for i in range(n)];strata=[0]*n
        table=Counter(zip(a,b));win=table[True,False];loss=table[False,True];m=win+loss
        p=min(1.,2*sum(math.comb(m,k) for k in range(min(win,loss)+1))/2**m) if m else 1.
        assert c['n']==n and c['left_only']==win and c['right_only']==loss and c['both_success']==table[True,True] and c['neither']==table[False,False]
        assert abs(c['difference_pp']-(sum(a)-sum(b))/n*100)<1e-12 and abs(c['exact_mcnemar_p']-p)<1e-12
        delta=np.array(a,dtype=int)-np.array(b,dtype=int);rng=np.random.Generator(np.random.PCG64(91427));draw=np.zeros(10000)
        groups={}
        for i,s in enumerate(strata):groups.setdefault(s,[]).append(i)
        for indices in groups.values():
            indices=np.array(indices);sample=rng.integers(len(indices),size=(10000,len(indices)))
            draw+=np.add.reduce(delta[indices][sample],axis=1)
        ci=np.quantile(draw/n*100,[.025,.975]);assert np.max(np.abs(ci-[c['ci_low_pp'],c['ci_high_pp']]))<1e-12
        checks.append(dict(left=c['left'],right=c['right'],n=n,paired_table=True,exact_combinatorial_p=p,bootstrap_reproduced=True))
    ps=[c for c in report['contrasts'] if c['role']=='primary'];ordered=sorted(ps,key=lambda c:c['exact_mcnemar_p']);adjusted=0.
    for k,c in enumerate(ordered):
        adjusted=max(adjusted,min(1.,c['exact_mcnemar_p']*(3-k)));assert abs(adjusted-c['holm_p'])<1e-12
    # Total distributions and pooled per-call quantiles independently assembled.
    for r in report['methods']:
        vals=[v for (suite,i,method,regime),v in raw.items() if (suite,method,regime)==(r['suite'],r['method'],r['regime'])]
        assert len(vals)==r['n'] and sum(v['delivery_before_deadline_success'] for v in vals)==r['delivered']
        times=np.array([t for v in vals for t in v['planning_latency_ms']])
        for field,q in [('decide_p50_ms',50),('decide_p90_ms',90),('decide_max_ms',100)]:assert abs(r[field]-np.percentile(times,q))<1e-9
    result=dict(status='PASSED',review='deterministic independent arithmetic/source path, same executor; no external/agent review claimed',comparisons=checks)
    (R/'independent-statistics-audit.json').write_text(json.dumps(result,indent=2)+'\n');return result

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('suite',choices=('development','development-v2','development-v2b','development-v2-composite','main','degradation','statistics'));a=p.parse_args()
    print(json.dumps(independent_statistics() if a.suite=='statistics' else audit_r2_composite() if a.suite=='development-v2-composite' else audit_suite(a.suite),indent=2))
