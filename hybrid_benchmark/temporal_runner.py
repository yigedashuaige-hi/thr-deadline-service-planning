"""Exclusive FAST-only coordinator for the independent temporal baseline study."""
import argparse, dataclasses, gzip, hashlib, json, os, resource, secrets, shutil, subprocess, sys, tarfile, time
from pathlib import Path
from .temporal_study import ID, ROOT, CONDITIONS, entries
R=Path(ROOT)
def digest(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def save(p,x):
    with Path(p).open('x') as f:json.dump(x,f,indent=2,sort_keys=True);f.write('\n')
def bindings():
    files={*Path('hybrid_benchmark').rglob('*.py'),*Path('planners').rglob('*.py'),Path('scripts/dev_container.sh'),
        Path('tests/test_temporal_kernel.py'),Path('tests/test_temporal_adapter.py'),Path('tests/test_temporal_runner.py'),R/'PROTOCOL.md',R/'analyze.py',R/'audit.py',R/'validate_r2.py'}
    return {str(p):digest(p) for p in sorted(files)}
def joblist(dev):
    return [dict(base=b,condition=c,entry=dataclasses.asdict(e)) for b,e in enumerate(entries(dev))
            for c in CONDITIONS[b%3:]+CONDITIONS[:b%3]]
def check_source(source):
    assert all(digest(p)==h for p,h in source.items()),'Frozen source changed'
def independence():
    # Metadata-only read: no historical decision or performance re-audit.
    old=set();paths=[]
    for p in Path('results').rglob('manifest.json'):
        if R in p.parents:continue
        try:m=json.loads(p.read_text())
        except (ValueError,OSError):continue
        for owner in (m.get('registry_entry',{}),m.get('config',{}),m):
            ss=owner.get('seeds',{}) if isinstance(owner,dict) else {}
            if isinstance(ss,dict):old.update(v for v in ss.values() if type(v)==int)
        paths.append(str(p))
    from .benchmark_registry import Split, registry
    from .phase7_6_sets import items
    from .phase7_7_sets import cells
    from .phase7_sets import sweep_entries
    from .computation_modality import entries as cde
    from .thr_v3_study import entries as v3
    from .phase8c_study import entries as p8
    planned=[e for s in Split for e in registry(s)]+[e for _,e in items()]+[c.entry for c in cells()]+list(sweep_entries())
    planned += [e for _,e in cde()+cde(True)+v3()+v3(True)+p8()+p8(True)]
    old.update(s for e in planned for s in dataclasses.asdict(e.seeds).values())
    new=[s for e in entries()+entries(True) for s in dataclasses.asdict(e.seeds).values()]
    assert len(new)==len(set(new)) and not set(new)&old
    return dict(status='PASSED',new_seed_count=len(new),historical_metadata_files=len(paths),old_unique_seeds=len(old),overlap=0)
def historical():
    f=Path('results/paper1-thr-v3-adoption-v1/freeze.json')
    old=json.loads(f.read_text())
    frozen={p:h for p,h in old['source'].items() if p.startswith(('planners/','hybrid_benchmark/'))}
    check_source(frozen)
    return dict(sources=frozen,freeze_sha256=digest(f),results_sha256=digest(f.parent/'RESULTS.md'))
def archive(path):
    p=path/'events.jsonl'
    if p.exists():
        target=p.with_suffix('.jsonl.gz')
        with p.open('rb') as a,gzip.open(target,'xb',compresslevel=6) as b:shutil.copyfileobj(a,b)
        with gzip.open(target,'rb') as a:assert hashlib.sha256(a.read()).hexdigest()==digest(p)
        p.unlink()
def verify_freeze():
    frozen=json.loads((R/'freeze.json').read_text())
    assert frozen['source']==bindings() and frozen['jobs']==joblist(False)
    check_source(frozen['source']);check_source(frozen['evidence'])
    assert digest(R/'frozen-source.tar.gz')==frozen['source_archive_sha256']
    return frozen
def start(dev):
    stage='development' if dev else 'formal'
    try:_start(dev)
    except BaseException as exc:
        p=R/stage
        if p.exists() and not (p/'complete.json').exists() and not (p/'stopped.json').exists():
            save(p/'stopped.json',dict(status='STOPPED_NO_REPLACEMENT',time=time.time(),error=type(exc).__name__+': '+str(exc)))
        raise
def _start(dev):
    stage='development' if dev else 'formal';p=R/stage
    assert not p.exists(),'Batch already exists: no retry'
    source=bindings()
    if not dev:
        frozen=verify_freeze();assert source==frozen['source']
    p.mkdir()
    save(p/'batch.json',dict(source=source,jobs=joblist(dev),started=time.time(),stage=stage))
    ledger=p/'ledger.jsonl'
    for index,job in enumerate(joblist(dev)):
        check_source(source)
        assert shutil.disk_usage('.').free>300_000_000,'storage floor reached; no current cell started'
        token=secrets.token_hex(16)
        claim=p/f'{index:03d}.claim.json';save(claim,dict(index=index,job=job,token=token,source=source))
        with ledger.open('a') as f:f.write(json.dumps(dict(index=index,status='STARTED',job=job,token=token,time=time.time()))+'\n');f.flush();os.fsync(f.fileno())
        env=dict(os.environ,TEMPORAL_CELL_TOKEN=token)
        with (p/'run.log').open('a') as log:
            child=subprocess.run([sys.executable,'-m','hybrid_benchmark.temporal_runner','cell',str(claim)],stdout=log,stderr=log,env=env)
        out=p/f'{index:03d}'
        if out.exists():archive(out)
        with ledger.open('a') as f:f.write(json.dumps(dict(index=index,status='CLOSED' if child.returncode==0 else 'FAILED',returncode=child.returncode,time=time.time()))+'\n')
        print(stage,index+1,'/',len(joblist(dev)),job['condition'],child.returncode,flush=True)
        if child.returncode:raise RuntimeError('Cell failed; raw retained, no replacement')
    save(p/'complete.json',dict(cells=len(joblist(dev)),source=source,time=time.time()))
def consume_claim(claim):
    path=Path(claim);obj=json.loads(path.read_text());token=os.environ.pop('TEMPORAL_CELL_TOKEN',None)
    assert token==obj['token'];check_source(obj['source'])
    assert path.parent.resolve() in ((R/'development').resolve(),(R/'formal').resolve())
    assert type(obj['index']) is int and obj['index']>=0
    assert path.name==f'{obj["index"]:03d}.claim.json'
    assert not (path.parent/'complete.json').exists() and not (path.parent/'stopped.json').exists()
    batch=json.loads((path.parent/'batch.json').read_text())
    assert obj['index']<len(batch['jobs'])
    assert obj['source']==batch['source'] and batch['jobs'][obj['index']]==obj['job']
    last=json.loads((path.parent/'ledger.jsonl').read_text().splitlines()[-1])
    assert last['status']=='STARTED' and last['index']==obj['index'] and last['token']==token and last['job']==obj['job']
    if path.parent.name=='formal':
        frozen=verify_freeze()
        assert frozen['source']==obj['source'] and frozen['jobs']==batch['jobs']
    used=path.with_suffix('.consumed')
    os.link(path,used);path.unlink() # exclusive hard-link: no overwrite or duplicate consumption
    return path,obj
def cell(claim):
    path,obj=consume_claim(claim)
    job=obj['job'];stage=path.parent.name;dev=stage=='development'
    assert joblist(dev)[obj['index']]==job
    out=path.parent/f'{obj["index"]:03d}'
    assert not out.exists()
    from .temporal_cc_fast import run
    started=time.perf_counter();result=run(entries(dev)[job['base']],job['condition'],str(out))
    save(out/'resources.json',dict(whole_process_peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        episode_wall_s=time.perf_counter()-started,pid=os.getpid()))
    print(job['condition'],result['termination'],result['termination_reason'],flush=True)
def freeze():
    assert not (R/'freeze.json').exists() and not (R/'formal').exists()
    assert json.loads((R/'development-audit.json').read_text())['status']=='PASSED'
    gate=json.loads((R/'preformal-gate.json').read_text())
    assert gate['status']=='PASSED' and gate['source']==bindings()
    check_source(gate['evidence'])
    assert (R/'preformal-tests.log').read_text().rstrip().endswith('OK')
    # R2 coordinator and dominated-edge check-order delta are explicitly bound
    # to finite development-public-input validation, never relabelled new episodes.
    validation=json.loads((R/'r2-validation.json').read_text())
    assert validation['status']=='PASSED' and validation['source']==bindings()
    design=independence();old=historical()
    # Public input generation/hashing only, no formal planner invocation.
    from .benchmark_generator import generate
    from .logging import canonical
    fingerprints=[]
    for e in entries():
        g=generate(e)
        fingerprints.append(dict(entry=e.instance_id,scenario_sha256=hashlib.sha256(canonical(g.scenario).encode()).hexdigest(),graph_sha256=hashlib.sha256(canonical(g.graph).encode()).hexdigest()))
    size=sum(p.stat().st_size for p in (R/'development').rglob('*') if p.is_file())
    projected=6*size+5_000_000
    assert shutil.disk_usage('.').free>300_000_000+projected,(projected,shutil.disk_usage('.').free)
    source=bindings()
    archive_path=R/'frozen-source.tar.gz'
    with tarfile.open(archive_path,'x:gz') as t:
        for p in source:t.add(p)
    save(R/'freeze.json',dict(study=ID,time=time.time(),source=source,independence=design,historical=old,evidence=gate['evidence'],source_archive_sha256=digest(archive_path),
        jobs=joblist(False),public_inputs=fingerprints,development_bytes=size,projected_formal_bytes=projected,
        configurations={m:dataclasses.asdict(__import__('hybrid_benchmark.temporal_study',fromlist=['planner']).planner(m.split('-',1)[1]).configuration) for m in CONDITIONS},
        image=os.environ.get('HYBRID_STANDARD_IMAGE'),host=dict(cpu=Path('/proc/cpuinfo').read_text(),affinity=sorted(os.sched_getaffinity(0)),memory=Path('/proc/meminfo').read_text())))
    print('FROZEN',len(source),'sources;144 cells; projected bytes',projected)
def main():
    p=argparse.ArgumentParser();p.add_argument('action',choices=('development','freeze','formal','cell'));p.add_argument('claim',nargs='?');a=p.parse_args()
    assert os.environ.get('HYBRID_STANDARD_IMAGE')=='sha256:bfccb67d3ec25092f63e3cf743062a3319e11a42e21e34b6d2dbaaca44a57c22'
    if a.action=='cell':cell(a.claim)
    elif a.action=='freeze':freeze()
    else:start(a.action=='development')
if __name__=='__main__':main()
