"""Independent budget study; frozen planning and runtime files are imported unchanged."""
from pathlib import Path
import argparse,dataclasses,gzip,hashlib,json,os,platform,shutil,subprocess,sys,time
ROOT=Path(__file__).resolve().parent
REPO=ROOT.parents[1]
sys.path.insert(0,str(REPO))
BUDGETS=(32,64,128,256,512)
CONDITIONS=tuple(f'MCTS-{b}' for b in BUDGETS)+('THR-Full','TD-Astar-Windows')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,x):
 with p.open('x') as f:json.dump(x,f,indent=2,sort_keys=True);f.write('\n')
def sources():return {str(p.relative_to(REPO)):sha(p) for d in ('planners','hybrid_benchmark','e1_public') for p in sorted((REPO/d).rglob('*.py'))}
def selection():
 from e1_public.design import entries,CATEGORIES
 all_entries=entries();selected=[]
 for c in range(4):
  for t,topology in enumerate(('parallel','ladder')):
   for deadline in range(3):
    for h,intensity in enumerate(('low','high')):
     scale=1+(c+t+deadline+h)%3;replicate=(c+2*t+deadline+h)%4
     candidates=[e for e in all_entries if e.category==CATEGORIES[c] and e.entry.topology==topology and e.entry.mission_window==deadline and e.intensity==intensity and e.entry.scale==scale]
     assert len(candidates)==4
     selected.append(candidates[replicate])
 return sorted(selected,key=lambda e:e.index)
def freeze():
 es=selection();jobs=[]
 for k,e in enumerate(es):
  order=CONDITIONS[k%7:]+CONDITIONS[:k%7]
  for m in order:jobs.append(dict(index=e.index,condition=m))
 save(ROOT/'freeze.json',dict(study='Independent MCTS budget sensitivity',client_date='2027-01-02',frozen_before_measurement=True,scientific_release='v1.0',budgets=BUDGETS,search_seed=1729,max_depth=64,wall_guard_s=5,macro_cap=64,conditions=CONDITIONS,selection_rule='one case per category x topology x deadline x intensity; scale=1+(c+t+d+h)%3; replicate=(c+2t+d+h)%4; no outcomes used',entries=[dataclasses.asdict(e) for e in es],jobs=jobs,source=sources(),driver_sha256=sha(Path(__file__)),environment=dict(python=sys.version,platform=platform.platform(),affinity=sorted(os.sched_getaffinity(0))),analysis=dict(primary=['success_count_by_condition','per_input_median_decision_latency_then_group_p90','episode_total_planning_ms'],secondary=['all_decision_p90','total_control_computation_ms','energy_and_deadline_slack_on_joint_success'],uncertainty='paired base-instance bootstrap, 10000 resamples; exploratory subset, no pooled E1 inference',retain='all budgets, all selected inputs, all outcomes; no outcome-based stopping or tuning')))
 print('FROZEN',len(es),len(jobs),flush=True)
def cell(index,condition,stage='formal'):
 f=json.loads((ROOT/'freeze.json').read_text());assert sources()==f['source'];assert sha(Path(__file__))==f['driver_sha256']
 from e1_public.design import entries
 import e1_public.methods as methods
 from e1_public.runtime import run
 original=methods.planner
 def factory(name):
  p=original(name)
  if condition.startswith('MCTS-'):
   b=int(condition.split('-')[1]);p.adapter.simulations=b
   p.configuration=dataclasses.replace(p.configuration,simulations=b)
   p.adapter.configuration=p.configuration
  return p
 methods.planner=factory
 method='BM-MCTS-style' if condition.startswith('MCTS-') else condition
 out=ROOT/stage/f'{index:04d}'/condition
 s=run(entries()[index],method,out)
 # Compression occurs after every measured/control timing interval.
 p=out/'events.jsonl'
 if p.exists():
  with p.open('rb') as src,gzip.open(out/'events.jsonl.gz','xb',compresslevel=6) as dst:shutil.copyfileobj(src,dst)
  p.unlink()
 save(out/'study-binding.json',dict(index=index,condition=condition,stage=stage,requested_budget=int(condition.split('-')[1]) if condition.startswith('MCTS-') else None,source_freeze_sha256=sha(ROOT/'freeze.json')))
 print(index,condition,int(s['delivery_before_deadline_success']),round(s['planning_latency_total_ms'],2),flush=True)
def runall():
 f=json.loads((ROOT/'freeze.json').read_text());assert not (ROOT/'ledger.jsonl').exists()
 with (ROOT/'ledger.jsonl').open('x') as ledger:
  for i,j in enumerate(f['jobs']):
   start=time.time();r=subprocess.run([sys.executable,str(Path(__file__)),'cell','--index',str(j['index']),'--condition',j['condition']],cwd=REPO)
   ledger.write(json.dumps(dict(sequence=i,**j,start=start,end=time.time(),returncode=r.returncode))+'\n');ledger.flush()
   if r.returncode:raise RuntimeError('Infrastructure failure; preserve all prior observations and stop')
 save(ROOT/'complete.json',dict(cells=len(f['jobs']),source_unchanged=sources()==f['source'],freeze_sha256=sha(ROOT/'freeze.json')))
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('action',choices=['freeze','run','cell']);p.add_argument('--index',type=int);p.add_argument('--condition');p.add_argument('--stage',default='formal');a=p.parse_args()
 if a.action=='freeze':freeze()
 elif a.action=='cell':cell(a.index,a.condition,a.stage)
 else:runall()
