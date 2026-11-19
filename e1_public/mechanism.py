"""Prespecified72 public inputs,864 timed calls and288 separate profiles. No episodes."""
import argparse,cProfile,dataclasses,gzip,hashlib,json,lzma,os,pickle,resource,subprocess,sys,time
from collections import defaultdict
from pathlib import Path
import numpy as np
from . import ROOT
from .design import entries,generate
from .environment import Backend
from .methods import Method
from .runner import sources,check,save,digest
from hybrid_benchmark.planning_budget import planning_budget,PlanningTimeout
R=Path(ROOT)/'mechanism'
CONDITIONS=('THR-Full','THR-Direct','TD-Astar-Windows','TD-Astar-Direct')

def prepare():
    R.mkdir(exist_ok=False);source=sources();freeze=json.loads((R.parent/'freeze.json').read_text());assert source==freeze['source']
    check(source);rows=[]
    for x in entries('mechanism'):
        g=generate(x);b=Backend(g.scenario)
        for j,t in enumerate((0,6,12)):
            if t:b.pay((t-(0,6,12)[j-1])*1_000_000_000)
            o=b.observe();i=x.index*3+j;p=R/f'input-{i:03d}.pkl.xz'
            with lzma.open(p,'xb',preset=1) as f:pickle.dump((o,g.graph),f,protocol=4)
            rows.append(dict(input=i,base=x.index,prefix_time_s=t,sha256=digest(p),forecast_id=o.forecast.forecast_id))
    save(R/'inputs.json',dict(source=source,inputs=rows,independent_bases=24,public_inputs=72))

def cell(index,method,repetition,profile=False):
    # Claim consumed before loading input or constructing the planner.
    token=os.environ.pop('E1_MECHANISM_TOKEN',None);claim=R/'claims'/f'{index}-{method}-{repetition}-{int(profile)}.json'
    value=json.loads(claim.read_text());assert token==value['token'];check(value['source'])
    os.link(claim,claim.with_suffix('.consumed'));claim.unlink()
    p=R/f'input-{index:03d}.pkl.xz';meta=json.loads((R/'inputs.json').read_text())['inputs'][index]
    assert digest(p)==meta['sha256']
    with lzma.open(p,'rb') as f:o,g=pickle.load(f)
    # Fresh process entrypoint/module import is recorded, not hidden free model construction.
    # Actual per-decision Method construction (PREPARATION in missions) reported separately.
    started=time.perf_counter_ns();m=Method(method);prepare_ns=time.perf_counter_ns()-started
    profiler=cProfile.Profile() if profile else None
    t=time.perf_counter_ns();d=None;error=None
    try:
        with planning_budget():
            if profiler:profiler.enable()
            try:d=m.decide(o,g,'e1-fixed-input')
            finally:
                if profiler:profiler.disable()
    except PlanningTimeout:error='planning_wall_time_cap'
    wall=time.perf_counter_ns()-t
    signature=None if d is None else m.signature(d)
    out=dict(input=index,base=meta['base'],prefix_time_s=meta['prefix_time_s'],method=method,repetition=repetition,
        profile=profile,constructor_ns=prepare_ns,complete_decide_ns=wall,error=error,
        status=None if d is None else d.status.value,signature=signature,
        signature_sha256=None if signature is None else hashlib.sha256(json.dumps(signature,sort_keys=True).encode()).hexdigest(),
        occupancy_work=m.occupancy_work(),rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    if profiler:
        import pstats
        stats=pstats.Stats(profiler);bins=defaultdict(float);functions=[]
        for (file,line,name),(cc,nc,tt,ct,callers) in stats.stats.items():
            if '/geometry.py' in file:tag='static_and_swept_geometry'
            elif '/e1_public/occupancy.py' in file or '/thr_v2/windows.py' in file:tag='occupancy_and_windows'
            elif '/thr/model.py' in file:tag='public_motion_model'
            elif '/e1_public/environment.py' in file:tag='issued_forecast_query'
            elif '/planners/' in file:tag='search_and_adapter'
            else:tag='other_python_and_packing'
            bins[tag]+=tt;functions.append(dict(file=file,line=line,name=name,calls=nc,self_s=tt,cumulative_s=ct))
        out['exclusive_profile_self_s']=dict(bins);out['profile_functions']=sorted(functions,key=lambda r:-r['self_s'])
    filename=R/('profiles' if profile else 'timings')/f'{index:03d}-{method}-{repetition}.json'
    save(filename,out)

def run():
    prepare();source=sources();(R/'claims').mkdir();(R/'timings').mkdir();(R/'profiles').mkdir()
    jobs=[]
    for i in range(72):
        for r in range(3):
            start=(i+r)%4
            jobs.extend((i,m,r,False) for m in CONDITIONS[start:]+CONDITIONS[:start])
    jobs.extend((i,m,0,True) for i in range(72) for m in CONDITIONS)
    save(R/'design.json',dict(source=source,jobs=jobs,timed_calls=864,profiles=288,clustering='24bases,3paid-prefix-times/base'))
    try:
        for n,(i,m,r,profile) in enumerate(jobs):
            import secrets
            token=secrets.token_hex(24);claim=R/'claims'/f'{i}-{m}-{r}-{int(profile)}.json'
            save(claim,dict(source=source,token=token,index=i,method=m,repetition=r,profile=profile))
            with (R/'ledger.jsonl').open('a') as f:f.write(json.dumps(dict(event='STARTED',index=n,input=i,method=m,repetition=r,profile=profile))+'\n');f.flush();os.fsync(f.fileno())
            with (R/'run.log').open('a') as log:
                child=subprocess.run([sys.executable,'-m','e1_public.mechanism','cell','--index',str(i),'--method',m,'--repetition',str(r),*(['--profile'] if profile else [])],
                    env=dict(os.environ,E1_MECHANISM_TOKEN=token),stdout=log,stderr=log)
            with (R/'ledger.jsonl').open('a') as f:f.write(json.dumps(dict(event='CLOSED' if child.returncode==0 else 'FAILED',index=n,returncode=child.returncode))+'\n');f.flush()
            if child.returncode:raise RuntimeError('mechanism infrastructure failure; retain without replacement')
            if n%24==0:print('mechanism',n+1,'/',len(jobs),flush=True)
        save(R/'complete.json',dict(status='COMPLETE',timed_calls=864,profiles=288))
    except BaseException as exc:
        save(R/'stopped.json',dict(status='BLOCKED_NO_REPLACEMENT',error=str(exc)));raise

def analyze():
    from .preflight import writecsv
    assert (R/'complete.json').exists()
    rows=[json.loads(p.read_text()) for p in sorted((R/'timings').glob('*.json'))];assert len(rows)==864
    profiles=[json.loads(p.read_text()) for p in sorted((R/'profiles').glob('*.json'))];assert len(profiles)==288
    groups=defaultdict(list)
    for r in rows:groups[r['input'],r['method']].append(r)
    mismatches=[];aggregates=[]
    for (i,m),rs in sorted(groups.items()):
        assert len(rs)==3
        hashes={r['signature_sha256'] for r in rs if not r['error']}
        if len(hashes)>1:mismatches.append(dict(input=i,method=m,reason='repeat_decision_changed'))
        aggregates.append(dict(input=i,base=i//3,prefix_time_s=rs[0]['prefix_time_s'],method=m,
            median_ms=float(np.median([r['complete_decide_ns']/1e6 for r in rs])),
            constructor_median_ms=float(np.median([r['constructor_ns']/1e6 for r in rs])),
            wallcaps=sum(r['error'] is not None for r in rs),signature_sha256=next(iter(hashes)) if len(hashes)==1 else None,
            expanded=rs[0]['signature']['diagnostics']['expanded_states'] if rs[0]['signature'] else None,
            rss_mib=float(np.median([r['rss_kib']/1024 for r in rs]))))
    comparisons=[]
    for i in range(72):
        for a,b in [('THR-Full','THR-Direct'),('TD-Astar-Windows','TD-Astar-Direct')]:
            left=next(r for r in aggregates if r['input']==i and r['method']==a);right=next(r for r in aggregates if r['input']==i and r['method']==b)
            if not left['wallcaps'] and not right['wallcaps'] and left['signature_sha256']!=right['signature_sha256']:
                mismatches.append(dict(input=i,left=a,right=b,reason='noncap_mechanism_discrepancy'))
            comparisons.append(dict(input=i,base=i//3,left=a,right=b,windows_ms=left['median_ms'],direct_ms=right['median_ms'],
                speedup=right['median_ms']/left['median_ms'],same_noncap_decision=left['signature_sha256']==right['signature_sha256'],
                cap_exception=bool(left['wallcaps'] or right['wallcaps'])))
    csvout=writecsv
    csvout(R/'timings.csv',[{k:r[k] for k in ('input','base','prefix_time_s','method','repetition','constructor_ns','complete_decide_ns','status','error','signature_sha256','rss_kib')} for r in rows])
    csvout(R/'aggregate.csv',aggregates);csvout(R/'paired.csv',comparisons)
    summary=[]
    for m in CONDITIONS:
        rs=[r for r in aggregates if r['method']==m]
        summary.append(dict(method=m,n_inputs=72,independent_bases=24,median_ms=float(np.median([r['median_ms'] for r in rs])),p90_ms=float(np.percentile([r['median_ms'] for r in rs],90)),expanded=sum(r['expanded'] or 0 for r in rs),wall_cap_calls=sum(r['wallcaps'] for r in rs)))
    clusters=[]
    for a in ('THR-Full','TD-Astar-Windows'):
        rs=[r for r in comparisons if r['left']==a]
        cube=np.array([r['speedup'] for r in rs]).reshape(24,3);rng=np.random.default_rng(91427)
        boot=np.median(cube[rng.integers(0,24,(10000,24))].reshape(10000,72),axis=1)
        lo,hi=np.percentile(boot,[2.5,97.5]);clusters.append(dict(method=a,median_speedup=float(np.median(cube)),ci_low=float(lo),ci_high=float(hi),cluster_n=24))
    # Factorial interaction of searcher and evaluator, preserving the common input.
    ratios={name:np.array([r['speedup'] for r in comparisons if r['left']==name]).reshape(24,3) for name in ('THR-Full','TD-Astar-Windows')}
    loginteraction=np.log(ratios['THR-Full'])-np.log(ratios['TD-Astar-Windows'])
    rng=np.random.default_rng(91427);boot=np.exp(np.mean(loginteraction[rng.integers(0,24,(10000,24))],axis=(1,2)))
    interval=np.percentile(boot,[2.5,97.5])
    interaction=dict(estimand='geometric mean THR speedup / TD-Astar speedup',ratio=float(np.exp(loginteraction.mean())),ci_low=float(interval[0]),ci_high=float(interval[1]),cluster_n=24,role='descriptive interaction; no new primary test')
    csvout(R/'summary.csv',summary);csvout(R/'clustered-speedup.csv',clusters)
    csvout(R/'profile-costs.csv',[dict(input=r['input'],method=r['method'],**r.get('exclusive_profile_self_s',{})) for r in profiles])
    out=dict(status='PASSED' if not mismatches else 'BLOCKED_MECHANISM_DISCREPANCY',mismatches=mismatches,summary=summary,clustered_speedup=clusters,searcher_window_interaction=interaction,
             limits='exposed diagnostic paid-prefix inputs; profiles not primary timings;24bases not72independent scenes; portable benefit, not THR-exclusive')
    (R/'analysis.json').write_text(json.dumps(out,indent=2)+'\n')
    assert not mismatches,mismatches
    return out

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('action',choices=('run','cell','analyze'));p.add_argument('--index',type=int);p.add_argument('--method');p.add_argument('--repetition',type=int);p.add_argument('--profile',action='store_true');a=p.parse_args()
    if a.action=='run':run()
    elif a.action=='cell':cell(a.index,a.method,a.repetition,a.profile)
    else:analyze()
