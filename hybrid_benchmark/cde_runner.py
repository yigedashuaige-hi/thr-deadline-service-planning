"""Exclusive serial C/D/E driver. Only FAST worlds, never Gazebo/native."""
import argparse,hashlib,json,os,tarfile,time
from dataclasses import asdict
from pathlib import Path
from .computation_modality import ROOT,ID,CONDITIONS,entries,planner
from .logging import canonical
from .phase7_6_runner import host_configuration
from .phase6_runner import STANDARD_IMAGE


def save(path,obj):
    with path.open('x') as f:json.dump(obj,f,indent=2,sort_keys=True);f.write('\n')

def bindings():
    files=sorted({*Path('hybrid_benchmark').rglob('*.py'),*Path('planners').rglob('*.py'),
                  Path('docs/COMPUTATION_MODALITY_PROTOCOL.md'),Path('scripts/dev_container.sh'),
                  Path('tests/test_computation_modality.py'),Path(ROOT)/'analyze.py',Path(ROOT)/'independent_audit.py'})
    return {str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}

def old_bindings():
    roots=[Path('results/phase7_6-confirmatory-20261003'),Path('results/phase7_7-mechanism-20261003'),
        Path('results/paper1-hf-lite-exploratory-v1/comprehensive-20261021-v1/evaluation')]
    files=[p for root in roots for p in root.rglob('*') if p.is_file()]
    files += list(Path('results/phase8a-comprehensive-20261020-v1').glob('*budget*.json'))
    return {str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(files)}

def validate_independence():
    from .benchmark_registry import registry,Split
    from .phase7_6_sets import items
    from .phase7_7_sets import cells
    from .phase7_sets import sweep_entries
    old=tuple(e for split in Split for e in registry(split))+tuple(e for _,e in items())+tuple(c.entry for c in cells())+sweep_entries()
    used={v for e in old for v in asdict(e.seeds).values()}
    selected=[e for _,e in entries()+entries(True)]
    new=[v for e in selected for v in asdict(e.seeds).values()]
    assert len(new)==len(set(new)) and not set(new)&used
    assert len(entries())==480 and len(CONDITIONS)==9
    return dict(formal_bases=480,formal_runs=4320,development_bases=8,development_runs=72,
        historical_seed_overlap=0,within_new_namespace_duplicate_seeds=0)

def freeze():
    root=Path(ROOT)
    if os.environ.get('HYBRID_STANDARD_IMAGE')!=STANDARD_IMAGE:raise ValueError('Use standard Docker')
    if 'FROZEN — paper1-computation-and-modality-v1' not in Path('docs/COMPUTATION_MODALITY_PROTOCOL.md').read_text():raise ValueError('Protocol not frozen')
    if not (root/'development'/'status.json').exists():raise ValueError('Development not complete')
    status=json.loads((root/'development'/'status.json').read_text())
    if status['status']!='complete' or status['completed']!=72:raise ValueError('Development incomplete')
    audit=json.loads((root/'development-audit-r2.json').read_text())
    if audit['cells']!=72 or audit['missing'] or audit['extra'] or audit['fee_and_mission_audits']!='all_checked' or audit.get('public_snapshot_cells_checked')!=72:raise ValueError('Independent development audit not passed')
    log=(root/'preformal-tests.log').read_text()
    if 'Ran 78 tests' not in log or not log.rstrip().endswith('OK'):raise ValueError('Preformal regression not passed')
    core=json.loads((root/'frozen-core-comparison.json').read_text())
    if core['mismatches'] or core['compared']!=23:raise ValueError('Frozen core altered')
    # cc_fast/core implementation predates the actual development launch.
    launch=(root/'development/batch.json').stat().st_mtime_ns
    if any(Path(n).stat().st_mtime_ns>launch for n in ('hybrid_benchmark/cc_fast.py','hybrid_benchmark/computation_modality.py')):raise ValueError('Development did not exercise this runtime source')
    b=bindings();old=old_bindings()
    save(root/'freeze.json',dict(study=ID,source=b,historical=old,design=validate_independence(),
        host=host_configuration(),conditions=CONDITIONS,entries=[dict(suite=s,entry=asdict(e)) for s,e in entries()],
        configurations={c:asdict(planner(c.split('-',1)[1]).configuration) for c in CONDITIONS},timestamp=time.time()))
    with tarfile.open(root/'frozen-source.tar.gz','x:gz') as tar:
        for p in b:tar.add(p)
    print('FROZEN',len(b),'sources;',len(old),'old files')

def batch(development=False):
    from .cc_fast import run
    if os.environ.get('HYBRID_STANDARD_IMAGE')!=STANDARD_IMAGE:raise ValueError('Use standard Docker')
    validate_independence()
    root=Path(ROOT)/('development' if development else 'formal')
    if not development:
        f=json.loads((Path(ROOT)/'freeze.json').read_text())
        if f['source']!=bindings():raise ValueError('Frozen source mismatch BEFORE invocation')
    root.mkdir(exist_ok=False)
    save(root/'batch.json',dict(study=ID,development=development,conditions=CONDITIONS,
        entries=[dict(suite=s,entry=asdict(e)) for s,e in entries(development)],host=host_configuration()))
    completed=0;attempted=0;active=None
    with (root/'attempts.jsonl').open('x') as ledger:
        try:
            for index,(suite,e) in enumerate(entries(development)):
                if not development and f['source']!=bindings():raise ValueError('Source changed during formal execution')
                order=CONDITIONS[index%9:]+CONDITIONS[:index%9]
                for condition in order:
                    active=dict(suite=suite,base=e.instance_id,condition=condition)
                    if not development and f['source']!=bindings():raise ValueError('Source changed BEFORE cell invocation')
                    if attempted>= (72 if development else 4320):raise ValueError('Budget exhausted')
                    attempted+=1;ledger.write(canonical(dict(event='STARTED',attempt=attempted,**active))+'\n');ledger.flush();os.fsync(ledger.fileno())
                    path=root/suite/e.family/e.instance_id.rsplit('/',1)[1]/condition
                    result=run(e,condition,path)
                    if not development and f['source']!=bindings():raise ValueError('Source changed DURING cell invocation; evidence affected')
                    completed+=1
                    ledger.write(canonical(dict(event='CLOSED',attempt=attempted,success=result['delivery_before_deadline_success'],**active))+'\n');ledger.flush()
                    print(canonical(dict(completed=completed,attempted=attempted,**active,termination=result['termination'])),flush=True)
            if not development and f['source']!=bindings():raise ValueError('Source changed before final close')
            save(root/'status.json',dict(status='complete',completed=completed,attempted=attempted))
        except BaseException as exc:
            save(root/'status.json',dict(status='BLOCKED_WITH_EVIDENCE',completed=completed,attempted=attempted,active=active,error=f'{type(exc).__name__}: {exc}'))
            raise
    return root

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mode',choices=('validate','development','freeze','formal'))
    a=p.parse_args()
    if a.mode=='validate':print(canonical(validate_independence()))
    elif a.mode=='freeze':freeze()
    else:print(batch(a.mode=='development'))
