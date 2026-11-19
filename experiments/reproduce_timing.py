"""Fresh-process timing of the recorded public inputs, same five-second guard."""
import argparse,json,lzma,pickle,resource,subprocess,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
CONDITIONS=('THR-Full','THR-Direct','TD-Astar-Windows','TD-Astar-Direct')
def main():
 p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);p.add_argument('--input',type=int);p.add_argument('--method',choices=CONDITIONS);p.add_argument('--repetition',type=int,default=0);p.add_argument('--limit',type=int);p.add_argument('--cell',action='store_true');a=p.parse_args()
 if a.cell:
  from e1_public.methods import Method
  from hybrid_benchmark.planning_budget import planning_budget,PlanningTimeout
  with lzma.open(ROOT/'data/timing'/f'input-{a.input:03d}.pkl.xz','rb') as stream:o,g=pickle.load(stream)
  t=time.perf_counter_ns();m=Method(a.method);prep=time.perf_counter_ns()-t
  t=time.perf_counter_ns();d=None;error=None
  try:
   with planning_budget():d=m.decide(o,g,'e1-fixed-input')
  except PlanningTimeout:error='planning_wall_time_cap'
  wall=time.perf_counter_ns()-t
  r=dict(input=a.input,base=a.input//3,method=a.method,repetition=a.repetition,constructor_ns=prep,complete_decide_ns=wall,error=error,signature=None if d is None else m.signature(d),occupancy_work=m.occupancy_work(),rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
  with a.output.open('x') as f:json.dump(r,f,indent=2)
  return
 a.output.mkdir(parents=True,exist_ok=False)
 jobs=[]
 for i in range(72):
  for r in range(3):
   start=(i+r)%4;jobs.extend((i,m,r) for m in CONDITIONS[start:]+CONDITIONS[:start])
 if a.input is not None:jobs=[j for j in jobs if j[0]==a.input]
 if a.method:jobs=[j for j in jobs if j[1]==a.method]
 if a.limit is not None:jobs=jobs[:a.limit]
 for i,m,r in jobs:subprocess.run([sys.executable,'-m','experiments.reproduce_timing','--cell','--input',str(i),'--method',m,'--repetition',str(r),'--output',str(a.output/f'{i:03d}-{m}-{r}.json')],check=True,cwd=ROOT)
if __name__=='__main__':main()
