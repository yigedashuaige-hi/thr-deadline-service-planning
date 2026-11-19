"""Exclusive serial independent THR-v3 study runner, no Gazebo/native entrypoints."""
import argparse,gzip,hashlib,json,lzma,os,resource,secrets,shutil,signal,subprocess,sys,tarfile,time
from dataclasses import asdict
from pathlib import Path
from .phase8c_study import ROOT,ID,CONDITIONS,entries,planner
from .phase6_runner import STANDARD_IMAGE
from .phase7_6_runner import host_configuration
R=Path(ROOT)
def save(path,obj):
    with path.open('x') as f:json.dump(obj,f,indent=2,sort_keys=True);f.write('\n')
def bindings():
    files=sorted({*Path('hybrid_benchmark').rglob('*.py'),*Path('planners').rglob('*.py'),Path('scripts/dev_container.sh'),
        Path('docs/PHASE8C_PROTOCOL.md'),Path('tests/test_thr_v3.py'),Path('tests/test_phase8c_runner.py'),Path('tests/test_phase8c.py'),R/'METHOD.md',R/'analyze.py',R/'independent_audit.py',R/'materialize.py',R/'finish_pipeline.py',R/'power_plan.py',R/'power-sensitivity.json',R/'development-design.json',R/'ablation-source.diff',R/'finalize_review.py',R/'mechanisms.py'})
    return {str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
def independence():
    from .cde_runner import validate_independence
    from .benchmark_registry import registry,Split
    from .phase7_6_sets import items
    from .phase7_7_sets import cells
    from .phase7_sets import sweep_entries
    from .computation_modality import entries as cde_entries
    old=tuple(e for split in Split for e in registry(split))+tuple(e for _,e in items())+tuple(c.entry for c in cells())+sweep_entries()+tuple(e for _,e in cde_entries()+cde_entries(True))
    from .thr_v3_study import entries as v3_entries
    old+=tuple(e for _,e in v3_entries()+v3_entries(True))
    old_seeds={s for e in old for s in asdict(e.seeds).values()}
    original_dev=R/'development/batch.json'
    if original_dev.exists():
        for job in json.loads(original_dev.read_text())['jobs']:
            old_seeds.update(job['entry']['seeds'].values())
    # Include sealed historical scenario manifests, including HF-lite where present.
    historical=json.loads(Path('results/thr-v3-stress-search-v1/freeze.json').read_text())['historical']
    for filename in historical:
        if filename.endswith('manifest.json'):
            m=json.loads(Path(filename).read_text());seed=m.get('config',{}).get('seeds',{})
            if isinstance(seed,dict):old_seeds.update(v for v in seed.values() if isinstance(v,int))
    fresh=[s for _,e in entries()+entries(True) for s in asdict(e.seeds).values()]
    assert len(fresh)==len(set(fresh)) and not set(fresh)&old_seeds
    assert len(entries())==480 and len(entries(True))==8
    return dict(formal_entries=480,nominal=192,stress=288,formal_runs=4320,duplicate_seeds=0,historical_seed_overlap=0)
def historical():
    previous=json.loads(Path('results/thr-v3-stress-search-v1/freeze.json').read_text())
    h=dict(previous['historical']);h.update(previous['source'])
    for path in Path('results/thr-v3-stress-search-v1').rglob('*'):
        if path.is_file() and '__pycache__' not in path.parts:h[str(path)]=hashlib.sha256(path.read_bytes()).hexdigest()
    for path in (R/'development').rglob('*'):
        if path.is_file():h[str(path)]=hashlib.sha256(path.read_bytes()).hexdigest()
    for path in (R/'development.log',R/'development-r1-disposition.json',R/'development-design-r1.json'):
        if path.exists():h[str(path)]=hashlib.sha256(path.read_bytes()).hexdigest()
    return h

def freeze():
    assert os.environ.get('HYBRID_STANDARD_IMAGE')==STANDARD_IMAGE
    assert not (R/'formal').exists() and not (R/'freeze.json').exists()
    assert shutil.disk_usage('.').free>2_000_000_000
    assert 'FROZEN BEFORE FIRST FORMAL INVOCATION' in Path('docs/PHASE8C_PROTOCOL.md').read_text()
    assert json.loads((R/'development-audit.json').read_text())['status']=='PASSED'
    assert (R/'preformal-regression.log').read_text().rstrip().endswith('OK')
    assert (R/'runner-tests.log').read_text().rstrip().endswith('OK')
    assert (R/'CODEX3_PREFORMAL_REVIEW.md').exists()
    gate=json.loads((R/'preformal-gate.json').read_text())
    assert gate['status']=='PASSED' and gate['source']==bindings()
    assert json.loads((R/'development-r2/batch.json').read_text())['source']==bindings(), 'Development did not test current source'
    assert all(hashlib.sha256(Path(p).read_bytes()).hexdigest()==d for p,d in gate['evidence'].items()), 'Stale gate evidence'
    old=json.loads(Path('results/thr-v3-stress-search-v1/freeze.json').read_text())
    assert all(hashlib.sha256(Path(p).read_bytes()).hexdigest()==d for p,d in old['source'].items())
    from tests.test_phase8c_runner import expected_runtime
    assert Path('hybrid_benchmark/phase8c_cc_fast.py').read_text()==expected_runtime()
    obj=dict(study=ID,design=independence(),timestamp=time.time(),source=bindings(),historical=historical(),
        entries=[dict(suite=s,entry=asdict(e)) for s,e in entries()],conditions=CONDITIONS,
        configurations={c:asdict(planner(c.split('-',1)[1]).configuration) for c in CONDITIONS},host=host_configuration())
    save(R/'freeze.json',obj)
    with tarfile.open(R/'frozen-source.tar.gz','x:gz') as tar:
        for p in obj['source']:tar.add(p)
    print('FROZEN',len(obj['source']),'sources',len(obj['historical']),'historical bindings',flush=True)
def archive_closed_cell(path):
    # Lossless output transport only, after execution/logger close. No model work.
    for name,source_open,target_open,suffix in (
        ('public_inputs.pkl.gz',gzip.open,lambda p,m:lzma.open(p,m,preset=1),'.xz'),
        ('events.jsonl',open,lambda p,m:gzip.open(p,m,compresslevel=6),'.gz')):
        src=path/name
        dst=path/('public_inputs.pkl.xz' if name.startswith('public') else name+suffix)
        tmp=dst.with_name(dst.name+'.partial')
        with source_open(src,'rb') as a,target_open(tmp,'wb') as b:shutil.copyfileobj(a,b,1024*1024)
        reader=lzma.open if name.startswith('public') else gzip.open
        with source_open(src,'rb') as a,reader(tmp,'rb') as b:
            while True:
                aa=a.read(1024*1024);bb=b.read(1024*1024);assert aa==bb
                if not aa:break
        os.replace(tmp,dst);src.unlink()

def run_child(arguments,log):
    """Forward coordinator interruption before exit so child can persist raw."""
    with subprocess.Popen(arguments,stdout=log,stderr=log) as child:
        try:
            code=child.wait()
        except BaseException:
            if child.poll() is None:
                child.send_signal(signal.SIGINT)
                try:child.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    child.kill();child.wait()
                    # An unresponsive child is an infrastructure failure with
                    # potentially missing raw, never a closed normal result.
            raise
        if code:raise subprocess.CalledProcessError(code,arguments)

def issue_claim(root,index,condition):
    folder=root/'claims';folder.mkdir(exist_ok=True)
    value=dict(index=index,condition=condition,token=secrets.token_hex(24),coordinator_pid=os.getpid())
    save(folder/f'{index:04d}-{condition}.json',value)
    return value['token']

def consume_claim(root,index,condition,token,base,development=False):
    """Exclusive invocation authorization, consumed before any planner/setup work."""
    assert type(index) is int and index>=0 and condition in CONDITIONS and token
    assert os.environ.get('HYBRID_STANDARD_IMAGE')==STANDARD_IMAGE
    assert not (root/'status.json').exists(), 'Closed batch cannot execute cells'
    batch=json.loads((root/'batch.json').read_text());assert batch['study']==ID
    claim=json.loads((root/'claims'/f'{index:04d}-{condition}.json').read_text())
    assert claim['index']==index and claim['condition']==condition and secrets.compare_digest(claim['token'],token)
    os.kill(claim['coordinator_pid'],0)
    record=json.loads((root/'attempts.jsonl').read_text().splitlines()[-1])
    assert record['event']=='STARTED' and record['condition']==condition
    assert record['claim_token']==token and record['index']==index
    assert (record['entry']['instance_id'] if development else record['base'])==base
    if development:
        assert index<len(batch['jobs']) and batch['jobs'][index]['entry']['instance_id']==base
        assert batch['jobs'][index]['condition']==condition
    else:
        assert index<len(batch['entries']) and batch['entries'][index]['entry']['instance_id']==base
        assert batch['conditions']==list(CONDITIONS)
    # Atomic exclusive open prevents duplicate child invocations even if the
    # parent has not yet written CLOSED. Failed execution still consumes claim.
    save(root/'claims'/f'{index:04d}-{condition}.consumed',dict(token=token,pid=os.getpid()))

def cell(index,condition,claim=None):
    assert type(index) is int and 0<=index<len(entries()) and condition in CONDITIONS
    f=json.loads((R/'freeze.json').read_text());s,e=entries()[index]
    assert f['source']==bindings() and condition in CONDITIONS
    consume_claim(R/'formal',index,condition,claim,e.instance_id)
    from .phase8c_cc_fast import run
    path=R/'formal'/s/e.family/e.instance_id.rsplit('/',1)[1]/condition
    try:
        result=run(e,condition,path)
    except BaseException as exc:
        if path.exists():
            save(path/'cell-failure.json',dict(error=f'{type(exc).__name__}: {exc}',peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss))
        raise
    peak=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    archive_closed_cell(path)
    save(path/'process.json',dict(peak_rss_kib=peak,post_archive_peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        memory_scope='fresh whole-episode Python process including inputs/pickle serialization; before lossless archive transformation',lossless_archive_roundtrip=True,pid=os.getpid()))
    assert f['source']==bindings()
    print(json.dumps(dict(success=result['delivery_before_deadline_success'],termination=result['termination'])),flush=True)
def formal():
    assert os.environ.get('HYBRID_STANDARD_IMAGE')==STANDARD_IMAGE
    f=json.loads((R/'freeze.json').read_text());assert f['source']==bindings()
    assert f['entries']==[dict(suite=s,entry=json.loads(json.dumps(asdict(e)))) for s,e in entries()]
    root=R/'formal';root.mkdir(exist_ok=False)
    save(root/'batch.json',dict(study=ID,entries=f['entries'],conditions=CONDITIONS,host=host_configuration()))
    attempted=completed=0;active=None
    with (root/'attempts.jsonl').open('x') as ledger:
        try:
            for i,(s,e) in enumerate(entries()):
                for c in CONDITIONS[i%9:]+CONDITIONS[:i%9]:
                    assert f['source']==bindings()
                    assert shutil.disk_usage('.').free>300_000_000, 'Disk safety floor: stop without retry'
                    token=issue_claim(root,i,c)
                    active=dict(base=e.instance_id,suite=s,condition=c,index=i,claim_token=token);attempted+=1;assert attempted<=4320
                    ledger.write(json.dumps(dict(event='STARTED',attempt=attempted,**active))+'\n');ledger.flush();os.fsync(ledger.fileno())
                    # Serial child allows process memory measurement without an invasive profiler.
                    with (root/'child-output.log').open('a') as log:
                        run_child([sys.executable,'-m','hybrid_benchmark.phase8c_runner','cell','--index',str(i),'--condition',c,'--claim',token],log)
                    path=root/s/e.family/e.instance_id.rsplit('/',1)[1]/c
                    summary=json.loads((path/'summary.json').read_text());assert f['source']==bindings()
                    completed+=1;record=dict(event='CLOSED',attempt=attempted,success=summary['delivery_before_deadline_success'],**active)
                    ledger.write(json.dumps(record)+'\n');ledger.flush();print(json.dumps(dict(completed=completed,attempted=attempted,termination=summary['termination'],**active)),flush=True)
                    tmp=root/'progress.tmp';tmp.write_text(json.dumps(dict(status='RUNNING',attempted=attempted,completed=completed,active=active)));os.replace(tmp,root/'progress.json')
            save(root/'status.json',dict(status='complete',attempted=attempted,completed=completed))
        except BaseException as exc:
            save(root/'status.json',dict(status='BLOCKED_WITH_EVIDENCE',attempted=attempted,completed=completed,active=active,error=f'{type(exc).__name__}: {exc}'));raise
def development():
    assert os.environ.get('HYBRID_STANDARD_IMAGE')==STANDARD_IMAGE
    root=R/'development-r2';root.mkdir(exist_ok=False)
    jobs=[dict(suite=s,entry=asdict(e),condition=c) for i,(s,e) in enumerate(entries(True)) for c in CONDITIONS[i%9:]+CONDITIONS[:i%9]]
    snapshot=bindings()
    save(root/'batch.json',dict(study=ID,jobs=jobs,source=snapshot,host=host_configuration()))
    with tarfile.open(root/'frozen-development-source.tar.gz','x:gz') as tar:
        for name in snapshot:tar.add(name)
    attempted=completed=0
    with (root/'attempts.jsonl').open('x') as ledger:
        try:
            for i,job in enumerate(jobs):
                attempted+=1;assert attempted<=72
                token=issue_claim(root,i,job['condition'])
                record=dict(attempt=attempted,index=i,claim_token=token,**job)
                ledger.write(json.dumps(dict(event='STARTED',**record))+'\n');ledger.flush();os.fsync(ledger.fileno())
                with (root/'child-output.log').open('a') as log:
                    run_child([sys.executable,'-m','hybrid_benchmark.phase8c_runner','development-cell','--index',str(i),'--claim',token],log)
                path=root/str(i+1).zfill(3)/job['condition']
                summary=json.loads((path/'summary.json').read_text());completed+=1
                ledger.write(json.dumps(dict(event='CLOSED',success=summary['delivery_before_deadline_success'],**record))+'\n');ledger.flush()
                print(json.dumps(dict(completed=completed,attempted=attempted,reason=summary['termination_reason'],**job)),flush=True)
            save(root/'status.json',dict(status='complete',attempted=attempted,completed=completed))
        except BaseException as exc:
            save(root/'status.json',dict(status='BLOCKED_WITH_EVIDENCE',attempted=attempted,completed=completed,error=f'{type(exc).__name__}: {exc}'));raise

def development_cell(index,claim=None):
    from .phase8c_cc_fast import run
    batch=json.loads((R/'development-r2/batch.json').read_text());assert batch['source']==bindings()
    assert type(index) is int and 0<=index<len(batch['jobs'])
    job=batch['jobs'][index]
    consume_claim(R/'development-r2',index,job['condition'],claim,job['entry']['instance_id'],True)
    from .benchmark_registry import BenchmarkEntry,Split
    from .scenario import Seeds
    d=dict(job['entry']);d['split']=Split(d['split']);d['seeds']=Seeds(**d['seeds']);e=BenchmarkEntry(**d)
    path=R/'development-r2'/str(index+1).zfill(3)/job['condition']
    result=run(e,job['condition'],path);peak=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    archive_closed_cell(path)
    save(path/'process.json',dict(peak_rss_kib=peak,post_archive_peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,lossless_archive_roundtrip=True))
    assert batch['source']==bindings()
    print(result['termination'],flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mode',choices=('validate','freeze','formal','cell','development','development-cell'));p.add_argument('--index',type=int);p.add_argument('--condition');p.add_argument('--claim');a=p.parse_args()
    if a.mode=='validate':print(json.dumps(independence()))
    elif a.mode=='freeze':freeze()
    elif a.mode=='formal':formal()
    elif a.mode=='development':development()
    elif a.mode=='development-cell':development_cell(a.index,a.claim)
    else:cell(a.index,a.condition,a.claim)
