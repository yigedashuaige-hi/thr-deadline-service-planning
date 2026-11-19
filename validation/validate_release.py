"""Validate portable scheduling and all recorded matrix counts; no planner calls."""
from pathlib import Path
import csv,gzip,json
from experiments.run_missions import matrix
ROOT=Path(__file__).resolve().parents[1]
def main():
 e0=matrix('e0','all');e1=matrix('e1','main');prediction=matrix('e1','degradation')
 assert (len(e0),len(e1),len(prediction))==(4320,4032,576)
 freeze0=json.loads((ROOT/'configs/e0/freeze.json').read_text());freeze1=json.loads((ROOT/'configs/e1/freeze.json').read_text())
 for i,j in enumerate(e0):assert j['entry']==freeze0['entries'][i//9]['entry']
 for jobs,key in [(e1,'main'),(prediction,'degradation')]:
  for job,old in zip(jobs,freeze1[key]):assert job['entry']==old['entry'] and job['condition']==old['method'] and job['regime']==old['regime']
 with gzip.open(ROOT/'data/recorded_summaries.jsonl.gz','rt') as stream:records=[json.loads(line) for line in stream]
 assert len(records)==8928 and len({(r['study'],r['path']) for r in records})==8928
 assert sum(1 for r in records if r['study']=='e0')==4320
 for name,n in [('e0/cells.csv',4320),('e1/episodes.csv',4608),('timing/timings.csv',864),('timing/aggregate.csv',288)]:assert len(list(csv.DictReader((ROOT/'data'/name).open())))==n
 print('PASS: frozen registry/seed/order mapping; 8928 summaries; complete E0/E1/timing matrices; no planner invoked')
if __name__=='__main__':main()
