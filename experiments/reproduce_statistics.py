"""Recompute the original E0/E1 analyses from immutable recorded outcomes."""
import argparse,csv,gzip,importlib.util,json,math,shutil
from collections import Counter
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1]

def typed(s):
 if s=='':return None
 try:return json.loads(s)
 except (ValueError,TypeError):return s

def equivalent(a,b,path='root'):
 if isinstance(a,dict):
  assert a.keys()==b.keys(),path
  for k in a:equivalent(a[k],b[k],path+'.'+str(k))
 elif isinstance(a,list):
  assert len(a)==len(b),path
  for i,(x,y) in enumerate(zip(a,b)):equivalent(x,y,path+f'[{i}]')
 elif isinstance(a,(float,int)) and not isinstance(a,bool):assert math.isclose(a,b,rel_tol=1e-10,abs_tol=1e-10),(path,a,b)
 else:assert a==b,(path,a,b)

def main():
 p=argparse.ArgumentParser();p.add_argument('--output',type=Path,default=Path('outputs/statistics'));a=p.parse_args();a.output.mkdir(parents=True,exist_ok=False)
 spec=importlib.util.spec_from_file_location('frozen_e0_analysis',ROOT/'analysis/frozen/e0_analyze.py');e0=importlib.util.module_from_spec(spec);spec.loader.exec_module(e0)
 rows=[{k:typed(v) for k,v in r.items()} for r in csv.DictReader((ROOT/'data/e0/cells.csv').open())];assert len(rows)==4320
 summaries={}
 with gzip.open(ROOT/'data/recorded_summaries.jsonl.gz','rt') as stream:
  for line in stream:
   r=json.loads(line)
   if r['study']=='e0':summaries[r['path']]=r['summary'];continue
   suite=r['study'].split('-',1)[1];folder=a.output/'e1'/suite/r['path'];folder.mkdir(parents=True)
   (folder/'summary.json').write_text(json.dumps(r['summary']))
   (folder/'resources.json').write_text(json.dumps(r['resources']))
 from hybrid_benchmark.phase8c_study import CONDITIONS
 contrasts=[e0.bootstrap(rows,'charged-thr_v3',right,suite) for suite in ('nominal','stress') for right in CONDITIONS if right!='charged-thr_v3']
 from hybrid_benchmark.phase8c_statistics import holm_adjust
 primary=[c for c in contrasts if c['primary']]
 for c,pv in zip(primary,holm_adjust([c['exact_p'] for c in primary])):c['holm_p']=pv
 statistics=[]
 for suite in ('nominal','stress'):
  for condition in CONDITIONS:
   rs=[r for r in rows if r['suite']==suite and r['condition']==condition];n=len(rs);k=sum(r['success'] for r in rs)
   calls=[t for path,s in summaries.items() if path.split('/')[0]==suite and path.split('/')[-1]==condition for t in s['planning_latency_ms']]
   statistics.append(dict(suite=suite,condition=condition,n=n,success=k,rate=k/n,ci95=e0.wilson(k,n),call_latency_ms=e0.desc(calls),episode_planning_s=e0.desc([r['planning_s'] for r in rs]),episode_max_s=e0.desc([r['planning_max_s'] for r in rs]),caps=sum(r['caps'] for r in rs),first_caps=sum(r['first_cap'] for r in rs),unknown=sum(r['unknown'] for r in rs),state_caps=sum(r['state_caps'] for r in rs),peak_rss_kib=e0.desc([r['peak_rss_kib'] for r in rs]),reasons=dict(Counter(r['reason'] for r in rs))))
 expected=json.loads((ROOT/'data/e0/analysis.json').read_text());equivalent(contrasts,expected['contrasts']);equivalent(statistics,expected['statistics'])
 (a.output/'e0.json').write_text(json.dumps(dict(statistics=statistics,contrasts=contrasts),indent=2)+'\n')
 from e1_public import analysis as e1
 e1.R=a.output/'e1'
 for suite,n in [('main',4032),('degradation',576)]:
  (e1.R/suite/'complete.json').write_text(json.dumps(dict(completed=n)))
 result=e1.analyze();equivalent(result,json.loads((ROOT/'data/e1/statistics.json').read_text()))
 # The original analyzer's administrative report is superseded by the release README.
 (e1.R/'RESULTS.md').unlink()
 from e1_public import mechanism
 mechanism.R=ROOT/'data/timing'
 # Tail bootstrap uses the supplied frozen aggregate/timing CSVs, writing only new outputs.
 source=(ROOT/'analysis/tail/tail_cluster_bootstrap.py').read_text()
 source=source.replace("ROOT = Path(__file__).resolve().parents[1]",'ROOT = Path('+repr(str(a.output.resolve()))+')')
 (a.output/'evidence').mkdir();(a.output/'analysis').mkdir()
 for name in ('e1_mechanism_timings.csv','e1_mechanism_aggregate.csv'):shutil.copyfile(ROOT/'data/paper'/name,a.output/'evidence'/name)
 exec(compile(source,str(ROOT/'analysis/tail/tail_cluster_bootstrap.py'),'exec'),{'__file__':str(ROOT/'analysis/tail/tail_cluster_bootstrap.py')})
 tail=json.loads((a.output/'analysis/tail_cluster_bootstrap.json').read_text());equivalent(tail,json.loads((ROOT/'analysis/tail/tail_cluster_bootstrap.json').read_text()))
 report=dict(e0_episodes=4320,e1_main_episodes=4032,e1_prediction_episodes=576,timed_calls=864,original_statistics_reproduced=True,new_performance_runs=0)
 (a.output/'validation.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
if __name__=='__main__':main()
