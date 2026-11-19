"""Self-contained sequential full research execution; no reviewer/physics paths."""
from pathlib import Path
import subprocess,sys,json,time,os
from . import ROOT
from .runner import sources,check,freeze,jobs,digest
R=Path(ROOT)

def invoke(module,*args):
    print('STAGE',module,*args,flush=True)
    subprocess.run([sys.executable,'-m',module,*args],check=True)

def gate():
    assert not (R/'freeze.json').exists()
    for name in ('development-v2-audit.json','independence.json'):
        assert json.loads((R/name).read_text())['status']=='PASSED'
    assert len(json.loads((R/'fingerprints-main.json').read_text()))==576
    from .preflight import writecsv
    import csv
    with (R/'environment-main.csv').open() as f:rows=list(csv.DictReader(f))
    assert len(rows)==1152 and sum(r['environment']=='E1' for r in rows)==576
    imposs=[r for r in rows if r['environment']=='E1' and r['optimistic_deadline_impossible']=='True']
    assert len(imposs)<.25*576, 'Too many structural deadline impossibilities; inspect generator before performance'
    assert all(float(r['optimistic_energy_lower_j'])<4950 for r in rows)
    # Require actual reopening complexity in all three treatment categories.
    for c in ('C1','C2','C3'):
        e1=[r for r in rows if r['category'].startswith(c) and r['environment']=='E1']
        e0=[r for r in rows if r['category'].startswith(c) and r['environment']=='E0']
        assert sum(int(r['ground_reopenings']) for r in e1)>sum(int(r['ground_reopenings']) for r in e0)
    dev=json.loads((R/'development-v2/batch.json').read_text())['source']
    # New offline analysis/tests may have been added after development. Executed
    # environment/search/runtime files must remain exactly those development tested.
    operational=('e1_public/environment.py','e1_public/design.py','e1_public/occupancy.py','e1_public/methods.py','e1_public/runtime.py')
    check({p:dev[p] for p in operational})
    assert (R/'preformal-tests-final.log').read_text().rstrip().endswith('OK')
    assert json.loads((R/'development-fixed-input-revalidation.json').read_text())['status']=='PASSED'
    assert (R/'analysis-fixture-tests.log').read_text().rstrip().endswith('OK')
    from .runner import historical
    historical()
    evidence_names=('development-v2-audit.json','independence.json','environment-main.csv','fingerprints-main.json',
                    'power-sensitivity.json','preformal-tests-final.log','analysis-fixture-tests.log','development-fixed-input-revalidation.json')
    evidence={str(R/n):digest(R/n) for n in evidence_names}
    obj=dict(status='PASSED',source=sources(),evidence=evidence,structural_deadline_impossibilities=len(imposs),
             main_episodes=len(jobs('main')),prediction_episodes=len(jobs('degradation')),
             final_candidate_development=56,historical_candidate_development=56,stage='preformal; no formal performance viewed',time=time.time())
    (R/'preformal-gate.json').write_text(json.dumps(obj,indent=2)+'\n')
    freeze()


def run():
    assert not (R/'PIPELINE.json').exists(),'Pipeline already initiated: no automatic retry'
    (R/'PIPELINE.json').write_text(json.dumps(dict(status='RUNNING',pid=os.getpid(),started=time.time()))+'\n')
    try:
        gate()
        invoke('e1_public.runner','main')
        invoke('e1_public.audit','main')
        invoke('e1_public.runner','degradation')
        invoke('e1_public.audit','degradation')
        invoke('e1_public.mechanism','run')
        invoke('e1_public.analysis')
        invoke('e1_public.audit','statistics')
        invoke('e1_public.mechanism','analyze')
        invoke('e1_public.materials')
        check(json.loads((R/'freeze.json').read_text())['source'])
        # Recheck all preserved historical code and metadata after the study.
        from .runner import historical
        now=historical();assert now==json.loads((R/'freeze.json').read_text())['historical']
        (R/'PIPELINE.json').write_text(json.dumps(dict(status='FORMAL_COMPLETE_AWAITING_USER_DECISION',ended=time.time()))+'\n')
    except BaseException as exc:
        (R/'PIPELINE.json').write_text(json.dumps(dict(status='BLOCKED_WITH_EVIDENCE',time=time.time(),error=type(exc).__name__+': '+str(exc)))+'\n')
        (R/'STATUS.json').write_text(json.dumps(dict(status='BLOCKED_WITH_EVIDENCE',error=str(exc),physics_worlds=0,manuscripts_modified=False))+'\n')
        raise

if __name__=='__main__':run()
