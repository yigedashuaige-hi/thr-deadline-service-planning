"""Serial fresh-process FAST coordinator, exclusive claims and immutable freeze."""
import argparse,dataclasses,gzip,hashlib,json,lzma,os,resource,secrets,shutil,subprocess,sys,tarfile,time
from pathlib import Path
from . import ID,ROOT
from .design import entries,generate
from .methods import METHODS,Method
R=Path(ROOT)
IMAGE='sha256:bfccb67d3ec25092f63e3cf743062a3319e11a42e21e34b6d2dbaaca44a57c22'

def digest(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def save(p,obj):
    with Path(p).open('x') as f:json.dump(obj,f,indent=2,sort_keys=True);f.write('\n');f.flush();os.fsync(f.fileno())
def sources():
    files={*Path('e1_public').rglob('*.py'),*Path('hybrid_benchmark').rglob('*.py'),*Path('planners').rglob('*.py'),Path('scripts/dev_container.sh'),
           Path('docs/PHASE9_PROTOCOL.md'),R/'METHOD.md',R/'USER_AUTHORIZATION.txt',R/'DEVELOPMENT_REVISION.md',*Path('tests').glob('test_e1_*.py')}
    return {str(p):digest(p) for p in sorted(files)}
def check(source):
    assert all(Path(p).exists() and digest(p)==h for p,h in source.items()),'Bound source changed'
def jobs(suite):
    if suite=='development-v2b':
        # Preformal administrative source-guard stop: only the24 unstarted jobs.
        return jobs('development-v2')[32:]
    methods=METHODS if suite in ('development','development-v2','main') else ('THR-Full','TD-Astar-Windows','BM-MCTS-style')
    result=[]
    for x in entries(suite):
        order=methods[x.index%len(methods):]+methods[:x.index%len(methods)]
        regimes=('default','degraded') if suite=='degradation' else ('default',)
        for i,m in enumerate(order):
            for regime in (regimes if (x.index+i)%2==0 else regimes[::-1]):
                result.append(dict(base=x.index,method=m,regime=regime,entry=dataclasses.asdict(x)))
    return result

def historical():
    path=Path('results/paper1-thr-v3-adoption-v1/freeze.json');old=json.loads(path.read_text())
    frozen={p:h for p,h in old['source'].items() if p.startswith(('hybrid_benchmark/','planners/'))}
    check(frozen)
    files=[path,path.parent/'RESULTS.md',Path('results/paper1-independent-temporal-v1/freeze.json'),
           Path('results/paper1-window-mechanism-v1/freeze.json')]
    return dict(frozen_sources=frozen,metadata={str(p):digest(p) for p in files if p.exists()})

def freeze():
    assert os.environ.get('HYBRID_STANDARD_IMAGE')==IMAGE
    assert not (R/'freeze.json').exists() and not (R/'main').exists()
    gate=json.loads((R/'preformal-gate.json').read_text());assert gate['status']=='PASSED' and gate['source']==sources()
    check(gate['evidence'])
    old=historical()
    devbytes=sum(p.stat().st_size for stage in ('development-v2','development-v2b') for p in (R/stage).rglob('*') if p.is_file())
    projected=devbytes/56*4608*1.5+150_000_000
    assert shutil.disk_usage('.').free>projected+400_000_000,('insufficient projected storage',projected)
    snapshot=sources();archive=R/'frozen-source.tar.gz'
    with tarfile.open(archive,'x:gz') as t:
        for p in snapshot:t.add(p,recursive=False)
    obj=dict(study=ID,client_date='2026-11-14',timestamp=time.time(),source=snapshot,evidence=gate['evidence'],historical=old,
             source_archive_sha256=digest(archive),main=jobs('main'),degradation=jobs('degradation'),
             mechanism=[dataclasses.asdict(e) for e in entries('mechanism')],
             configurations={m:dataclasses.asdict(Method(m).configuration) for m in METHODS},
             image=IMAGE,host=dict(cpu=Path('/proc/cpuinfo').read_text(),memory=Path('/proc/meminfo').read_text(),
                 affinity=sorted(os.sched_getaffinity(0)),python=sys.version),projected_formal_bytes=projected)
    save(R/'freeze.json',obj);print('FROZEN',len(obj['main']),len(obj['degradation']),flush=True)

def archive(path):
    for srcname,targetname,reader,writer in [('events.jsonl','events.jsonl.gz',open,gzip.open),('public_inputs.pkl.gz','public_inputs.pkl.xz',gzip.open,lzma.open)]:
        p=path/srcname
        if not p.exists():continue
        q=path/targetname
        if writer is lzma.open:
            with reader(p,'rb') as a,writer(q,'xb',preset=1) as b:shutil.copyfileobj(a,b)
        else:
            with reader(p,'rb') as a,writer(q,'xb',compresslevel=6) as b:shutil.copyfileobj(a,b)
        h=hashlib.sha256();j=hashlib.sha256()
        with reader(p,'rb') as a,writer(q,'rb') as b:
            while True:
                aa=a.read(1024*1024);bb=b.read(1024*1024)
                assert aa==bb
                if not aa:break
                h.update(aa);j.update(bb)
        assert h.digest()==j.digest();p.unlink()

def start(suite):
    assert os.environ.get('HYBRID_STANDARD_IMAGE')==IMAGE
    root=R/suite;assert not root.exists(),'No restart or replacement of a started batch'
    snapshot=sources()
    if suite not in ('development','development-v2','development-v2b'):
        f=json.loads((R/'freeze.json').read_text());assert f['source']==snapshot;check(f['source']);check(f['evidence'])
        assert f[suite]==jobs(suite)
        assert digest(R/'frozen-source.tar.gz')==f['source_archive_sha256']
    root.mkdir();alljobs=jobs(suite);save(root/'batch.json',dict(study=ID,source=snapshot,jobs=alljobs,suite=suite,started=time.time()))
    ledger=root/'ledger.jsonl'
    def record(x):
        with ledger.open('a') as f:f.write(json.dumps(x)+'\n');f.flush();os.fsync(f.fileno())
    try:
        for i,job in enumerate(alljobs):
            check(snapshot);assert shutil.disk_usage('.').free>400_000_000,'storage floor'
            token=secrets.token_hex(24)
            claim=root/f'{i:04d}.claim.json';save(claim,dict(index=i,job=job,source=snapshot,token=token,owner=os.getpid()))
            record(dict(event='STARTED',index=i,job=job,token=token,time=time.time()))
            env=dict(os.environ,E1_CLAIM_TOKEN=token)
            with (root/'run.log').open('a') as log:
                child=subprocess.run([sys.executable,'-m','e1_public.runner','cell',str(claim)],stdout=log,stderr=log,env=env)
            out=root/f'{i:04d}'
            if out.exists():archive(out)
            record(dict(event='CLOSED' if child.returncode==0 else 'FAILED',index=i,returncode=child.returncode,time=time.time()))
            if child.returncode:raise RuntimeError(f'Cell {i} infrastructure failure; no retry')
            summary=json.loads((out/'summary.json').read_text())
            tmp=root/'progress.tmp';tmp.write_text(json.dumps(dict(status='RUNNING',completed=i+1,total=len(alljobs),last=job,termination=summary['termination'])));os.replace(tmp,root/'progress.json')
            print(suite,i+1,'/',len(alljobs),job['method'],summary['termination'],flush=True)
        save(root/'complete.json',dict(status='COMPLETE',attempted=len(alljobs),completed=len(alljobs),source=snapshot,ended=time.time()))
    except BaseException as exc:
        save(root/'stopped.json',dict(status='BLOCKED_NO_REPLACEMENT',error=type(exc).__name__+': '+str(exc),time=time.time()));raise

def consume(claim):
    path=Path(claim);obj=json.loads(path.read_text());token=os.environ.pop('E1_CLAIM_TOKEN',None)
    assert token and secrets.compare_digest(token,obj['token']);check(obj['source']);os.kill(obj['owner'],0)
    assert path.parent.resolve() in [(R/s).resolve() for s in ('development','development-v2','development-v2b','main','degradation')]
    assert not (path.parent/'complete.json').exists() and not (path.parent/'stopped.json').exists()
    batch=json.loads((path.parent/'batch.json').read_text());i=obj['index']
    assert type(i) is int and 0<=i<len(batch['jobs']) and path.name==f'{i:04d}.claim.json'
    assert batch['source']==obj['source'] and batch['jobs'][i]==obj['job']
    last=json.loads((path.parent/'ledger.jsonl').read_text().splitlines()[-1]);assert last['event']=='STARTED' and last['index']==i and last['token']==token
    assert last['job']==obj['job']
    os.link(path,path.with_suffix('.consumed'));path.unlink()
    return path,obj

def cell(claim):
    path,obj=consume(claim);job=obj['job'];suite=path.parent.name
    item=entries('development-v2' if suite=='development-v2b' else suite)[job['base']];assert dataclasses.asdict(item)==job['entry'] or json.loads(json.dumps(dataclasses.asdict(item)))==job['entry']
    from .runtime import run
    out=path.parent/f'{obj["index"]:04d}';t=time.perf_counter()
    try:
        result=run(item,job['method'],out,job['regime'])
        save(out/'resources.json',dict(whole_process_peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            episode_wall_s=time.perf_counter()-t,pid=os.getpid(),source_scope='fresh process incl raw serialization; no invasive memory profiler'))
        print(job['method'],result['termination_reason'],flush=True)
    except BaseException as exc:
        out.mkdir(exist_ok=True,parents=True)
        save(out/'infrastructure-failure.json',dict(error=type(exc).__name__+': '+str(exc),time=time.time(),job=job));raise

def main():
    p=argparse.ArgumentParser();p.add_argument('action',choices=('development','development-v2','development-v2b','freeze','main','degradation','cell'));p.add_argument('claim',nargs='?');a=p.parse_args()
    if a.action=='freeze':freeze()
    elif a.action=='cell':cell(a.claim)
    else:start(a.action)
if __name__=='__main__':main()
