"""Exclusive serial independent THR-v3 study runner, no Gazebo/native entrypoints."""
import argparse,gzip,hashlib,json,lzma,os,resource,shutil,subprocess,sys,tarfile,time
from dataclasses import asdict
from pathlib import Path
from .thr_v3_study import ROOT,ID,CONDITIONS,entries,planner
from .phase6_runner import STANDARD_IMAGE
from .phase7_6_runner import host_configuration
R=Path(ROOT)
def save(path,obj):
    with path.open('x') as f:json.dump(obj,f,indent=2,sort_keys=True);f.write('\n')
def bindings():
    files=sorted({*Path('hybrid_benchmark').rglob('*.py'),*Path('planners').rglob('*.py'),Path('scripts/dev_container.sh'),
        Path('docs/THR_V3_STRESS_PROTOCOL.md'),Path('tests/test_thr_v3.py'),Path('tests/test_thr_v3_study.py'),R/'METHOD.md',R/'analyze.py',R/'independent_audit.py',R/'materialize.py',R/'finish_pipeline.py'})
    return {str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
def independence():
    from .cde_runner import validate_independence
    from .benchmark_registry import registry,Split
    from .phase7_6_sets import items
    from .phase7_7_sets import cells
    from .phase7_sets import sweep_entries
    from .computation_modality import entries as cde_entries
    old=tuple(e for split in Split for e in registry(split))+tuple(e for _,e in items())+tuple(c.entry for c in cells())+sweep_entries()+tuple(e for _,e in cde_entries()+cde_entries(True))
    old_seeds={s for e in old for s in asdict(e.seeds).values()}
    # Include sealed historical scenario manifests, including HF-lite where present.
    historical=json.loads(Path('results/paper1-computation-and-modality-v1/freeze.json').read_text())['historical']
    for filename in historical:
        if filename.endswith('manifest.json'):
            m=json.loads(Path(filename).read_text());seed=m.get('config',{}).get('seeds',{})
            if isinstance(seed,dict):old_seeds.update(v for v in seed.values() if isinstance(v,int))
    fresh=[s for _,e in entries()+entries(True) for s in asdict(e.seeds).values()]
    assert len(fresh)==len(set(fresh)) and not set(fresh)&old_seeds
    assert len(entries())==480 and len(entries(True))==8
    return dict(formal_entries=480,nominal=192,stress=288,formal_runs=1440,duplicate_seeds=0,historical_seed_overlap=0)
def historical():
    previous=json.loads(Path('results/paper1-computation-and-modality-v1/freeze.json').read_text())
    h=dict(previous['historical']);h.update(previous['source'])
    for p in Path('results/paper1-computation-and-modality-v1').rglob('*'):
        if p.is_file() and '__pycache__' not in p.parts:h[str(p)]=hashlib.sha256(p.read_bytes()).hexdigest()
    return h

def freeze():
    assert os.environ.get('HYBRID_STANDARD_IMAGE')==STANDARD_IMAGE
    assert not (R/'formal').exists() and not (R/'freeze.json').exists()
    assert shutil.disk_usage('.').free>2_000_000_000
    assert 'FROZEN BEFORE FIRST FORMAL INVOCATION' in Path('docs/THR_V3_STRESS_PROTOCOL.md').read_text()
    assert json.loads((R/'development-audit.json').read_text())['status']=='PASSED'
    assert (R/'preformal-regression.log').read_text().rstrip().endswith('OK')
    assert (R/'storage-tests.log').read_text().rstrip().endswith('OK')
    old=json.loads(Path('results/paper1-computation-and-modality-v1/freeze.json').read_text())
    assert all(hashlib.sha256(Path(p).read_bytes()).hexdigest()==d for p,d in old['source'].items())
    # The CC-Fast intervention is byte-identical except study identity/factory.
    expected=Path('hybrid_benchmark/cc_fast.py').read_text().replace('from .computation_modality import planner','from .thr_v3_study import planner').replace("study='paper1-computation-and-modality-v1'","study='thr-v3-stress-search-v1'")
    assert Path('hybrid_benchmark/thr_v3_cc_fast.py').read_text()==expected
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

def cell(index,condition):
    f=json.loads((R/'freeze.json').read_text());s,e=entries()[index]
    assert f['source']==bindings() and condition in CONDITIONS
    from .thr_v3_cc_fast import run
    path=R/'formal'/s/e.family/e.instance_id.rsplit('/',1)[1]/condition
    result=run(e,condition,path)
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
                for c in CONDITIONS[i%3:]+CONDITIONS[:i%3]:
                    assert f['source']==bindings()
                    active=dict(base=e.instance_id,suite=s,condition=c);attempted+=1;assert attempted<=1440
                    ledger.write(json.dumps(dict(event='STARTED',attempt=attempted,**active))+'\n');ledger.flush();os.fsync(ledger.fileno())
                    # Serial child allows process memory measurement without an invasive profiler.
                    with (root/'child-output.log').open('a') as log:
                        subprocess.run([sys.executable,'-m','hybrid_benchmark.thr_v3_runner','cell','--index',str(i),'--condition',c],stdout=log,stderr=log,check=True)
                    path=root/s/e.family/e.instance_id.rsplit('/',1)[1]/c
                    summary=json.loads((path/'summary.json').read_text());assert f['source']==bindings()
                    completed+=1;record=dict(event='CLOSED',attempt=attempted,success=summary['delivery_before_deadline_success'],**active)
                    ledger.write(json.dumps(record)+'\n');ledger.flush();print(json.dumps(dict(completed=completed,attempted=attempted,termination=summary['termination'],**active)),flush=True)
                    tmp=root/'progress.tmp';tmp.write_text(json.dumps(dict(status='RUNNING',attempted=attempted,completed=completed,active=active)));os.replace(tmp,root/'progress.json')
            save(root/'status.json',dict(status='complete',attempted=attempted,completed=completed))
        except BaseException as exc:
            save(root/'status.json',dict(status='BLOCKED_WITH_EVIDENCE',attempted=attempted,completed=completed,active=active,error=f'{type(exc).__name__}: {exc}'));raise
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mode',choices=('validate','freeze','formal','cell'));p.add_argument('--index',type=int);p.add_argument('--condition');a=p.parse_args()
    if a.mode=='validate':print(json.dumps(independence()))
    elif a.mode=='freeze':freeze()
    elif a.mode=='formal':formal()
    else:cell(a.index,a.condition)
