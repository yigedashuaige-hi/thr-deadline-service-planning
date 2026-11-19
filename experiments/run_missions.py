"""Portable scheduling around byte-identical frozen episode kernels.

Each cell gets a fresh process and a new directory. Recorded data are read-only.
"""
import argparse,dataclasses,json,resource,subprocess,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

def matrix(study,suite):
 if study=='e0':
  from hybrid_benchmark.phase8c_study import entries,CONDITIONS
  jobs=[]
  for i,(group,e) in enumerate(entries(suite=='development')):
   if suite!='all' and group!=suite:continue
   for c in CONDITIONS[i%9:]+CONDITIONS[:i%9]:jobs.append(dict(study=study,group=group,entry=dataclasses.asdict(e),condition=c,regime='default'))
  return jobs
 from e1_public.runner import jobs as frozen_jobs
 return [dict(study=study,group=suite,entry=j['entry'],condition=j['method'],regime=j['regime']) for j in frozen_jobs(suite)]

def e0_entry(d):
 from hybrid_benchmark.benchmark_registry import BenchmarkEntry,Split
 from hybrid_benchmark.scenario import Seeds
 return BenchmarkEntry(**dict(d,split=Split(d['split']),seeds=Seeds(**d['seeds'])))

def cell(job,out):
 if job['study']=='e0':
  from hybrid_benchmark.phase8c_cc_fast import run
  summary=run(e0_entry(job['entry']),job['condition'],out)
 else:
  from e1_public.runtime import run
  from e1_public.design import Entry
  d=job['entry'];entry=Entry(**dict(d,entry=e0_entry(d['entry'])))
  summary=run(entry,job['condition'],out,job['regime'])
 memory=dict(whole_process_peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
 (out/'release_process.json').write_text(json.dumps(memory)+'\n')
 print(json.dumps({k:summary[k] for k in ('condition','delivery_before_deadline_success','termination','termination_reason','planning_calls','planning_latency_total_ms')},indent=2))

def main():
 p=argparse.ArgumentParser();p.add_argument('--study',choices=('e0','e1'),default='e1');p.add_argument('--suite',default='development-v2');p.add_argument('--method');p.add_argument('--base',type=int);p.add_argument('--limit',type=int);p.add_argument('--output',type=Path,required=True);p.add_argument('--cell',type=Path);p.add_argument('--demo',action='store_true');a=p.parse_args()
 if a.cell:return cell(json.loads(a.cell.read_text()),a.output)
 if a.demo:a.study='e1';a.suite='development-v2';a.method='THR-Full';a.base=0
 jobs=matrix(a.study,a.suite)
 if a.base is not None:
  if a.study=='e1':jobs=[j for j in jobs if j['entry']['index']==a.base]
  else:
   bases=list(dict.fromkeys(j['entry']['instance_id'] for j in jobs));jobs=[j for j in jobs if j['entry']['instance_id']==bases[a.base]]
 if a.method:jobs=[j for j in jobs if j['condition']==a.method or j['condition']=='charged-'+a.method]
 if a.limit is not None:jobs=jobs[:a.limit]
 if not jobs:raise ValueError('No matching cells')
 a.output=a.output.resolve()
 if not a.output.is_relative_to(ROOT/'results/reproductions'):raise ValueError('Use a new directory under results/reproductions/')
 a.output.mkdir(parents=True,exist_ok=False)
 (a.output/'design.json').write_text(json.dumps(jobs,indent=2)+'\n')
 for i,j in enumerate(jobs):
  path=a.output/f'job-{i:04d}.json';path.write_text(json.dumps(j)+'\n')
  subprocess.run([sys.executable,'-m','experiments.run_missions','--cell',str(path),'--output',str(a.output/f'{i:04d}')],check=True,cwd=ROOT)
 (a.output/'complete.json').write_text(json.dumps(dict(completed=len(jobs)))+'\n')
if __name__=='__main__':main()
