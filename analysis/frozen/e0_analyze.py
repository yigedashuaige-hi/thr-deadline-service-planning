"""Independent read-only raw parser, fixed paired statistics; never imports runner."""
import csv,gzip,hashlib,json,lzma,math,pickle,statistics
from collections import Counter,defaultdict
from dataclasses import asdict
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parent
from hybrid_benchmark.phase8c_study import CONDITIONS
PRIMARY={('stress','charged-thr_v2'),('nominal','charged-thr_v3_air_disabled'),('nominal','charged-forward')}
def load(p):return json.loads(p.read_text())
def close(a,b,tol=5e-7):assert math.isclose(a,b,abs_tol=tol,rel_tol=1e-9),(a,b)
def write(p,j):p.write_text(json.dumps(j,indent=2,allow_nan=False)+'\n')
def csvout(path,rows):
    with path.open('w') as f:
        w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)));w.writeheader();w.writerows(rows)
def desc(x):return dict(n=len(x),mean=float(np.mean(x)) if x else None,p50=float(np.quantile(x,.5)) if x else None,p90=float(np.quantile(x,.9)) if x else None,max=max(x) if x else None)
def exact(b,c):
    n=b+c
    return 1. if n==0 else min(1.,2*sum(math.comb(n,k) for k in range(min(b,c)+1))/2**n)
def wilson(k,n):
    z=1.959963984540054;p=k/n;d=1+z*z/n;a=(p+z*z/(2*n))/d;h=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/d
    return [a-h,a+h]
def parse(path,suite,entry,condition,*,formal=False):
    manifest=load(path/'manifest.json');summary=load(path/'summary.json')
    eventpath=path/'events.jsonl'
    if eventpath.exists():events=[json.loads(l) for l in eventpath.read_text().splitlines()]
    else:
        with gzip.open(path/'events.jsonl.gz','rt') as stream:events=[json.loads(l) for l in stream]
    assert manifest['study']=='paper1-thr-v3-adoption-v1' and manifest['registry_entry']==entry and manifest['condition']==condition
    assert [e['sequence'] for e in events]==list(range(len(events))) and events[-1]['payload']==summary
    assert all(a['sim_time']<=b['sim_time']+1e-8 for a,b in zip(events,events[1:]))
    obs=[e['payload'] for e in events if e['event_type']=='observation'];ds=[e['payload'] for e in events if e['event_type']=='planner_decision']
    xs=[e['payload'] for e in events if e['event_type']=='execution_result'];fs=[e['payload'] for e in events if e['event_type']=='fee']
    opener=lzma.open if (path/'public_inputs.pkl.xz').exists() else gzip.open
    with opener(path/('public_inputs.pkl.xz' if opener is lzma.open else 'public_inputs.pkl.gz'),'rb') as f:public=pickle.load(f)
    assert len(public)==len(obs)==len(ds)==summary['planning_calls']
    for i,(o,pub) in enumerate(zip(obs,public)):
        assert pub.__class__.__module__=='hybrid_benchmark.contracts' and not hasattr(pub,'scenario') and not hasattr(pub,'seeds')
        assert asdict(pub.robot)==o['robot'] and pub.sim_time==o['robot']['sim_time']
        assert pub.forecast.forecast_id==o['forecast_id'] and pub.forecast.issue_time==o['issue_time']<=pub.sim_time+1e-8
        assert len(pub.history)==i and isinstance(pub.forecast.frames,tuple)
        assert json.loads(json.dumps(asdict(pub.route_layout)))==manifest['config']['layout']
        assert json.loads(json.dumps(asdict(pub.mission)))==manifest['config']['mission']
    cfg=manifest['planner_configuration'];assert cfg['wall_time_cap_s']==5 and cfg['macro_budget']==64
    method=condition.split('-',1)[1];assert cfg['state_limit']==(None if method=='bm_mcts' else 3000)
    if method=='bm_mcts':assert (cfg['simulations'],cfg['max_depth'],cfg['search_seed'])==(256,64,1729)
    if formal:
        assert cfg==load(ROOT/'freeze.json')['configurations'][condition]
        memory=load(path/'process.json')
        assert memory['lossless_archive_roundtrip'] and memory['post_archive_peak_rss_kib']>=memory['peak_rss_kib']>0
    cursor=0.;paid=0;energy=exposure=0.
    for e in events:
        p=e['payload']
        if e['event_type']=='fee':
            assert p['category'] in ('PREPARATION','FORECAST_ACCESS','PLANNING','DISPATCH') and type(p['measured_ns']) is int and p['measured_ns']>=0
            assert p['paid_ns']==(p['measured_ns'] if condition.startswith('charged-') else 0)
            close(p['start'],cursor,2e-8);close(p['end']-p['start'],p['paid_ns']/1e9,2e-8);cursor=p['end'];paid+=p['paid_ns'];energy+=p['energy_j'];exposure+=p['exposure_s']
        elif e['event_type']=='execution_result':
            close(p['start_time'],cursor,2e-8);cursor=p['end_time'];energy+=p['energy_used_j'];exposure+=p['hazard_exposure']
    close(cursor,summary['sim_time']);close(energy,summary['energy_used_j']);close(exposure,summary['hazard_exposure_s'])
    assert paid==summary['total_paid_fee_ns'] and fs==summary['fee_events']
    assert len(xs)==summary['macro_count'];assert len(ds)==len(summary['planning_latency_ms'])
    assert [d['diagnostics'] for d in ds]==summary['planning_work']
    for t,f in zip(summary['planning_latency_ms'],[f for f in fs if f['category']=='PLANNING']):close(t,f['measured_ns']/1e6)
    close(sum(summary['planning_latency_ms']),summary['planning_latency_total_ms'])
    # Success comes only from recorded physical-fast execution with paid service.
    mission=manifest['config']['mission']
    delivered=bool(xs) and xs[-1]['mission_status']=='SUCCEEDED' and xs[-1]['delivery_time'] is not None and xs[-1]['delivery_time']<=mission['deadline_s']+1e-8
    assert delivered==summary['delivery_before_deadline_success']
    if delivered:
        x=xs[-1];hold=public[len(xs)-1].delivery_hold_s;trace=x['actual_mode_trace'];target=mission['delivery_target']
        distance=lambda a,b:math.dist([a[k] for k in ('x','y','z')],[b[k] for k in ('x','y','z')])
        for a,b in zip(trace,trace[1:]):
            dt=b['sim_time']-a['sim_time']
            valid=b['mode']=='GROUND' and b['speed_mps']<=1e-8 and a['speed_mps']<=1e-8 and distance(a['pose'],b['pose'])<=1e-8 and distance(b['pose'],target)<=mission['delivery_radius_m']
            hold=hold+dt if valid else 0.
            if b['sim_time']==x['delivery_time']:break
        assert hold>=mission['delivery_hold_s']-1e-7,(path,hold)
    cap=lambda d:d['reason']=='planning_wall_time_cap' or (method=='bm_mcts' and (d['diagnostics'] or {}).get('budget_exhausted',False) and (d['diagnostics'] or {}).get('simulations',256)<256)
    dw=[d['diagnostics'] or {} for d in ds];sw=[d.get('search_work') or {} for d in dw]
    row=dict(base=entry['instance_id'],suite=suite,family=entry['family'],topology=entry['topology'],scale=entry['scale'],window=entry['mission_window'],condition=condition,
        success=int(delivered),reason=summary['termination_reason'],termination=summary['termination'],deadline_s=summary['deadline_s'],delivery_s=summary['delivery_time_s'],mission_s=summary['sim_time'],
        paid_s=paid/1e9,planning_s=summary['planning_latency_total_ms']/1e3,planning_max_s=summary['planning_latency_max_ms']/1e3,
        calls=len(ds),caps=sum(map(cap,ds)),first_cap=int(bool(ds) and cap(ds[0])),state_caps=sum(d['reason']=='state_limit_reached' for d in ds),unknown=int(summary['termination']=='UNKNOWN'),
        expanded=sum(d.get('expanded_states') or 0 for d in dw),simulations=sum(d.get('simulations',0) for d in dw),
        generated=sum(w.get('generated',0) for w in sw),dominated=sum(w.get('exact_state_dominated',0) for w in sw),deadline_pruned=sum(w.get('deadline_pruned',0) for w in sw),incumbent_pruned=sum(w.get('incumbent_pruned',0) for w in sw),
        energy_j=summary['energy_used_j'],exposure_s=summary['hazard_exposure_s'],ground_m=summary['ground_distance_m'],air_m=summary['air_distance_m'],transitions=summary['completed_mode_transitions'],
        peak_rss_kib=load(path/'process.json')['peak_rss_kib'] if formal else None,raw=str(path))
    return row,manifest,events,summary

def development():
    root=ROOT/'development-r2';batch=load(root/'batch.json')
    assert load(root/'status.json')==dict(status='complete',attempted=72,completed=72)
    from hybrid_benchmark.phase8c_study import entries
    from hybrid_benchmark.phase8c_runner import bindings
    expected=[dict(suite=s,entry=json.loads(json.dumps(asdict(e))),condition=c) for i,(s,e) in enumerate(entries(True)) for c in CONDITIONS[i%9:]+CONDITIONS[:i%9]]
    assert batch['jobs']==expected and len(expected)==72
    assert batch['source']==bindings()
    ledger=[json.loads(l) for l in (root/'attempts.jsonl').read_text().splitlines()]
    assert len(ledger)==144
    rows=[];shared={}
    for i,j in enumerate(batch['jobs']):
        path=root/str(i+1).zfill(3)/j['condition'];r,m,es,s=parse(path,j['suite'],j['entry'],j['condition'])
        rows.append(r);key=j['entry']['instance_id'];values={k:m[k] for k in ('registry_entry','config','route_graph')}
        assert key not in shared or shared[key]==values;shared[key]=values
        assert m['planner_configuration']==json.loads(json.dumps(asdict(__import__('hybrid_benchmark.phase8c_study',fromlist=['planner']).planner(j['condition'].split('-',1)[1]).configuration)))
        for offset,event in enumerate(('STARTED','CLOSED')):
            record=ledger[2*i+offset]
            assert record['event']==event and record['attempt']==i+1 and record['index']==i
            assert all(record[k]==j[k] for k in ('suite','entry','condition'))
            if event=='CLOSED':assert record['success']==bool(r['success'])
        memory=load(path/'process.json');assert memory['lossless_archive_roundtrip'] and memory['peak_rss_kib']>0
        if j['condition']=='charged-thr_v3_air_disabled':
            assert all(x['payload']['macro']['desired_mode']=='GROUND' for x in es if x['event_type']=='planner_decision' and x['payload'].get('macro'))
            assert s['air_distance_m']==0 and s['completed_mode_transitions']==0
    assert len(rows)==72 and len(shared)==8 and len(list(root.rglob('summary.json')))==72
    csvout(ROOT/'development-cells.csv',rows)
    write(ROOT/'development-audit.json',dict(status='PASSED',cells=72,bases=8,fee_mission_energy_public_stream='all_checked',exceptions=0))
    print('DEVELOPMENT_AUDIT_PASS',72)

def bootstrap(rows,left,right,suite):
    paired=defaultdict(dict)
    for r in rows:
        if r['suite']==suite:paired[r['base']][r['condition']]=r
    groups=defaultdict(list)
    for v in paired.values():
        a,b=v[left],v[right];key=(a['family'],a['topology'])+((a['scale'],) if suite=='stress' else ())
        groups[key].append((a,b))
    rng=np.random.Generator(np.random.PCG64(93571));weights=[];pairs=[]
    for key,items in sorted(groups.items()):
        weights.append(rng.multinomial(len(items),np.ones(len(items))/len(items),size=10000));pairs.extend(items)
    weights=np.concatenate(weights,axis=1);n=len(pairs)
    result={}
    for field in ('success','state_caps','unknown','caps','planning_s','energy_j','paid_s','expanded','transitions'):
        values=np.array([a[field]-b[field] for a,b in pairs]);draws=weights@values/n
        result[field]=dict(mean=float(np.mean(values)),ci95=np.quantile(draws,[.025,.975]).tolist())
    b=sum(a['success'] and not z['success'] for a,z in pairs);c=sum(z['success'] and not a['success'] for a,z in pairs)
    return dict(suite=suite,left=left,right=right,n=n,both_success=sum(a['success'] and z['success'] for a,z in pairs),left_only=b,right_only=c,neither=sum(not a['success'] and not z['success'] for a,z in pairs),
        exact_p=exact(b,c) if (suite,right) in PRIMARY else None,primary=(suite,right) in PRIMARY,estimates=result)

def formal():
    root=ROOT/'formal';freeze=load(ROOT/'freeze.json');batch=load(root/'batch.json')
    assert load(root/'status.json')==dict(status='complete',attempted=4320,completed=4320)
    assert batch['entries']==freeze['entries'] and batch['conditions']==list(CONDITIONS)
    ledger=[json.loads(l) for l in (root/'attempts.jsonl').read_text().splitlines()];assert len(ledger)==8640
    output=ROOT/'analysis';output.mkdir(exist_ok=True)
    rows=[];cases={};decisions=[];fees=[];attempt=0
    for i,item in enumerate(batch['entries']):
        e=item['entry'];suite=item['suite'];common=None;initial=set()
        for c in CONDITIONS[i%9:]+CONDITIONS[:i%9]:
            path=root/suite/e['family']/e['instance_id'].rsplit('/',1)[1]/c
            r,m,es,s=parse(path,suite,e,c,formal=True);rows.append(r);cases[e['instance_id'],c]=(None,s)
            values={k:m[k] for k in ('registry_entry','config','route_graph')}
            assert common is None or values==common;common=values
            initial.add(next(z['payload']['forecast_id'] for z in es if z['event_type']=='initial_observation'))
            for stage in ('STARTED','CLOSED'):
                record=ledger[2*attempt+int(stage=='CLOSED')];assert record['event']==stage and record['attempt']==attempt+1 and record['base']==e['instance_id'] and record['condition']==c
                if stage=='CLOSED':assert record['success']==bool(r['success'])
            attempt+=1
            for z in es:
                if z['event_type']=='planner_decision':decisions.append(dict(base=r['base'],suite=suite,condition=c,time=z['sim_time'],**{k:json.dumps(v) if isinstance(v,dict) else v for k,v in z['payload'].items()}))
                if z['event_type']=='fee':fees.append(dict(base=r['base'],suite=suite,condition=c,**{k:json.dumps(v) if isinstance(v,(dict,list)) else v for k,v in z['payload'].items()}))
        assert len(initial)==1
    assert Counter(r['suite'] for r in rows)==dict(nominal=1728,stress=2592)
    assert len({r['base'] for r in rows})==480
    assert len(list(root.rglob('summary.json')))==4320
    csvout(output/'cells.csv',rows);csvout(output/'decisions.csv',decisions);csvout(output/'fees.csv',fees)
    comparisons=[bootstrap(rows,'charged-thr_v3',right,suite) for suite in ('nominal','stress') for right in CONDITIONS if right!='charged-thr_v3']
    from hybrid_benchmark.phase8c_statistics import holm_adjust
    ranked=[c for c in comparisons if c['primary']]
    for c,adjusted in zip(ranked,holm_adjust([c['exact_p'] for c in ranked])):
        c['holm_p']=adjusted
    assert len(ranked)==3
    stats=[]
    for suite in ('nominal','stress'):
        for c in CONDITIONS:
            rs=[r for r in rows if r['suite']==suite and r['condition']==c];n=len(rs);k=sum(r['success'] for r in rs)
            calls=[v for r in rs for v in cases[r['base'],c][1]['planning_latency_ms']]
            stats.append(dict(suite=suite,condition=c,n=n,success=k,rate=k/n,ci95=wilson(k,n),call_latency_ms=desc(calls),
                episode_planning_s=desc([r['planning_s'] for r in rs]),episode_max_s=desc([r['planning_max_s'] for r in rs]),
                caps=sum(r['caps'] for r in rs),first_caps=sum(r['first_cap'] for r in rs),unknown=sum(r['unknown'] for r in rs),state_caps=sum(r['state_caps'] for r in rs),
                peak_rss_kib=desc([r['peak_rss_kib'] for r in rs]),reasons=dict(Counter(r['reason'] for r in rs))))
    mechanisms=[]
    for item in batch['entries']:
        b=item['entry']['instance_id'];group={r['condition']:r for r in rows if r['base']==b}
        mechanisms.append(dict(base=b,suite=item['suite'],**{c.replace('charged-','')+'_'+k:group[c][k] for c in CONDITIONS for k in ('success','reason','state_caps','paid_s','planning_s','air_m','expanded')}))
    csvout(output/'all-base-mechanisms.csv',mechanisms)
    audit=dict(status='ALL_RAW_CHECKED',cells=4320,bases=480,ledger_events=8640,public_streams=4320,physics_worlds=0)
    result=dict(status='PHASE8C_ANALYZED',audit=audit,statistics=stats,contrasts=comparisons,numpy=np.__version__)
    write(output/'analysis.json',result);write(output/'audit.json',audit)
    print('RAW_AUDIT_PASS',4320)
if __name__=='__main__':
    import sys
    development() if len(sys.argv)>1 and sys.argv[1]=='development' else formal()
