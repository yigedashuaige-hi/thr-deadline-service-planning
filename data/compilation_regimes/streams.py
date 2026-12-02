"""Bounded occupancy-only cost experiment; no search or mission execution."""
import argparse,csv,gzip,hashlib,json,lzma,math,os,pickle,platform,sys,time
from dataclasses import asdict
from pathlib import Path
from collections import defaultdict
from hybrid_benchmark.contracts import Mode
from hybrid_benchmark.planning_budget import planning_budget,PlanningTimeout
from planners.thr.model import ExecutionEstimate
from e1_public.occupancy import Direct,Windows

ROOT=Path(__file__).resolve().parent
OLD=Path('results/phase9-e1-public-v1/mechanism')
BASES=(0,5,6,11,12,17,18,23)
FAMILIES=('short_ground','long_ground','vertical')
DEMANDS=((1,1),(8,1),(32,1),(32,4),(128,4))

def digest(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def exclusive(p,x):
    with Path(p).open('x') as f:json.dump(x,f,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
def load(base):
    result=[]
    for t in (0,1):
        with lzma.open(OLD/f'input-{base*3+t:03d}.pkl.xz','rb') as f:result.append(pickle.load(f))
    return result
def pool(observation,graph,family):
    model=ExecutionEstimate(observation,graph)
    if family=='vertical':
        es=[e for v in graph.vertices for mode in (Mode.GROUND,Mode.AIR) for e in model.edges(v.name,mode) if e.kind in ('TAKEOFF','LAND')]
    else:
        es=[e for v in graph.vertices for e in model.edges(v.name,Mode.GROUND) if e.kind=='MOVE']
    es=sorted(es,key=lambda e:(e.duration_s,e.name,e.from_mode.value),reverse=(family=='long_ground'))
    assert len(es)>=4,(family,len(es))
    return es[:4]
def jobs():
    out=[]
    for b in BASES:
        for family in FAMILIES:
            for n,u in DEMANDS:
                for refresh in (False,True) if n>1 else (False,):
                    out.append(dict(base=b,family=family,queries=n,unique=u,refresh=refresh,arithmetic='canonical'))
            out.append(dict(base=b,family=family,queries=32,unique=1,refresh=False,arithmetic='fractional_nextafter'))
    return out
def bound_sources():
    f=json.loads(Path('results/phase9-e1-public-v1/freeze.json').read_text())
    source=dict(f['source'])
    for name in ('streams.py','PROTOCOL.md','test_streams.py'):source[str(ROOT/name)]=digest(ROOT/name)
    for b in BASES:
        for i in (b*3,b*3+1):source[str(OLD/f'input-{i:03d}.pkl.xz')]=digest(OLD/f'input-{i:03d}.pkl.xz')
    return source
def check(f):
    for p,h in f['sources'].items():assert digest(p)==h,('source changed',p)

class MeteredWindows(Windows):
    def __init__(self,o):super().__init__(o);self.build_ns=0
    def _build(self,edge):
        t=time.perf_counter_ns()
        try:return super()._build(edge)
        finally:self.build_ns+=time.perf_counter_ns()-t

def execute(spec,method,inputs,edges,instrumented=False):
    cls=Direct if method=='Direct' else (MeteredWindows if instrumented else Windows)
    n,u=spec['queries'],spec['unique'];times=[6.25+j/128 for j in range(n)]
    if spec['arithmetic']=='fractional_nextafter':times=[math.nextafter(t,math.inf) for t in times]
    results=[];phases=[];queries=[];error=None;current=0;evaluator=None
    overall=time.perf_counter_ns()
    try:
        with planning_budget(5.):
            for j,departure in enumerate(times):
                version=int(spec['refresh'] and j>=n//2)
                if evaluator is None or version!=current:
                    current=version;t=time.perf_counter_ns();evaluator=cls(inputs[version][0]);init=time.perf_counter_ns()-t
                    phases.append(dict(version=version,forecast_id=evaluator.forecast.forecast_id,init_ns=init,start_query=j))
                edge=edges[j%u]
                if instrumented:
                    before=getattr(evaluator,'build_ns',0);t=time.perf_counter_ns()
                    answer=evaluator.feasible(edge,departure)
                    elapsed=time.perf_counter_ns()-t;build=getattr(evaluator,'build_ns',0)-before
                    queries.append(dict(query=j,version=version,edge=edge.name,departure_s=departure,
                                        total_ns=elapsed,build_ns=build,nonbuild_ns=elapsed-build,answer=answer))
                else:answer=evaluator.feasible(edge,departure)
                results.append(answer)
                # Copy counters at the end of each phase, not inside timed query calls.
                if j==n-1 or (spec['refresh'] and j==n//2-1):
                    phases[-1]['work']=asdict(evaluator.work) if method=='Windows' else dict(feasibility_calls=evaluator.calls,forecast_query_calls=evaluator.queries,cached_cell_times=len(evaluator._cache))
    except PlanningTimeout:error='WALL_CAP_UNKNOWN'
    except Exception as exc:error=type(exc).__name__+': '+str(exc)
    total=time.perf_counter_ns()-overall
    return dict(method=method,instrumented=instrumented,total_ns=total,answers=results,
                phases=phases,query_measurements=queries,error=error,completed_queries=len(results),
                result_sha256=hashlib.sha256(json.dumps(results).encode()).hexdigest())

def freeze():
    assert not (ROOT/'freeze.json').exists()
    assert os.environ.get('HYBRID_STANDARD_IMAGE')=='sha256:bfccb67d3ec25092f63e3cf743062a3319e11a42e21e34b6d2dbaaca44a57c22'
    assert json.loads((ROOT/'test-results.json').read_text())['status']=='PASSED'
    data=[]
    for b in BASES:
        loaded=load(b)
        assert loaded[0][1]==loaded[1][1] and loaded[0][0].forecast.forecast_id!=loaded[1][0].forecast.forecast_id
        for family in FAMILIES:
            es=pool(*loaded[0],family)
            assert 6.25+127/128+max(e.duration_s for e in es)<min(x[0].forecast.valid_times[-1] for x in loaded)
            data.append(dict(base=b,family=family,edges=[dict(name=e.name,kind=e.kind,from_mode=e.from_mode.value,to_mode=e.to_mode.value,
                duration_s=e.duration_s,occupancy_samples=len(e.occupancy)) for e in es],
                inputs=[dict(forecast_id=x[0].forecast.forecast_id,issue_time=x[0].forecast.issue_time,observation_time=x[0].sim_time) for x in loaded]))
    design=jobs();assert len(design)==240
    exclusive(ROOT/'freeze.json',dict(study='paper1-compilation-regimes-v1',sources=bound_sources(),
        frozen_at=time.time(),jobs=design,assets=data,timed_streams=1440,instrumented_streams=480,
        independent_scene_claim=False,exposed_bases=8,python=sys.version,platform=platform.platform(),
        per_stream_wall_limit_s=5.,repeats=3,seed=91201,original_search_caps_unchanged=True))
    print('FROZEN240pairedworkloads;1440timed+480instrumentedstreams;no planner/mission run',flush=True)

def run():
    f=json.loads((ROOT/'freeze.json').read_text());check(f)
    out=ROOT/'streams';out.mkdir(exist_ok=False)
    ledger=ROOT/'stream-ledger.jsonl'
    def record(x):
        with ledger.open('a') as w:w.write(json.dumps(x)+'\n');w.flush();os.fsync(w.fileno())
    cached={b:load(b) for b in BASES};raw=[]
    try:
        for i,spec in enumerate(f['jobs']):
            edges=pool(*cached[spec['base']][0],spec['family'])
            for instrumented in (False,True):
                for repetition in range(1 if instrumented else 3):
                    pair=[];order=('Direct','Windows') if (i+repetition+instrumented)%2==0 else ('Windows','Direct')
                    for method in order:
                        name=f'{i:03d}-{repetition}-{int(instrumented)}-{method}.json'
                        record(dict(event='STARTED',name=name,spec=spec,time=time.time()))
                        result=execute(spec,method,cached[spec['base']],edges,instrumented)
                        result.update(workload=i,repetition=repetition,spec=spec)
                        exclusive(out/name,result);record(dict(event='CLOSED',name=name,error=result['error'],time=time.time()))
                        pair.append(result)
                        if result['error'] and result['error']!='WALL_CAP_UNKNOWN':raise RuntimeError(result['error'])
                    if all(not x['error'] for x in pair):assert pair[0]['answers']==pair[1]['answers'],('PREDICATE_MISMATCH',i,repetition)
            if i%12==0:
                check(f);(ROOT/'progress.json').write_text(json.dumps(dict(completed=i+1,total=len(f['jobs']))))
                print(i+1,'/',len(f['jobs']),flush=True)
        check(f);exclusive(ROOT/'complete.json',dict(status='COMPLETE',workloads=240,timed_streams=1440,instrumented_streams=480,ended=time.time()))
    except BaseException as exc:
        exclusive(ROOT/'stopped.json',dict(status='STOPPED_NO_REPLACEMENT',reason=str(exc)));raise

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('action',choices=('freeze','run'));args=a.parse_args()
    freeze() if args.action=='freeze' else run()
