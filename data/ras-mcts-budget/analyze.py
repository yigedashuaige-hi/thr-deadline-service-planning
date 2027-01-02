"""Read-only reconstruction of the complete prespecified independent budget study."""
from pathlib import Path
import csv,json,math,hashlib,sys
import numpy as np
R=Path(__file__).resolve().parent
METHODS=[f'MCTS-{b}' for b in (32,64,128,256,512)]+['THR-Full','TD-Astar-Windows']
def csvout(p,rows):
 with p.open('w',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def wilson(k,n):
 z=1.959963984540054;p=k/n;den=1+z*z/n;mid=(p+z*z/(2*n))/den;half=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/den;return mid-half,mid+half
def run():
 freeze=json.loads((R/'freeze.json').read_text());assert (R/'complete.json').exists(),'Require all prespecified cells'
 rows=[];raw={}
 for job in freeze['jobs']:
  i,m=job['index'],job['condition'];p=R/'formal'/f'{i:04d}'/m
  s=json.loads((p/'summary.json').read_text());b=json.loads((p/'study-binding.json').read_text());assert b['index']==i and b['condition']==m
  raw[i,m]=s;lat=s['planning_latency_ms'];success=int(s['delivery_before_deadline_success']);budget=int(m.split('-')[1]) if m.startswith('MCTS') else 0
  sim=[w.get('simulations') for w in s['planning_work'] if w.get('simulations') is not None]
  row=dict(index=i,condition=m,budget=budget,success=success,episode_median_decision_ms=float(np.median(lat)) if lat else 0.,planning_total_ms=s['planning_latency_total_ms'],control_total_ms=s['total_measured_fee_ns']/1e6,planning_calls=len(lat),energy_j=s['energy_used_j'],deadline_s=s['deadline_s'],delivery_s=s['delivery_time_s'],slack_s=s['deadline_s']-s['delivery_time_s'] if success else None,guard_hit=int(any(w.get('budget_exhausted',False) and (w.get('simulations') or 0)<budget for w in s['planning_work'])) if budget else 0,min_completed_simulations=min(sim,default=None),max_completed_simulations=max(sim,default=None),termination=s['termination'],reason=s['termination_reason'])
  rows.append(row)
 indices=sorted({r['index'] for r in rows});assert len(indices)==48 and len(rows)==336
 for m in METHODS:assert len([r for r in rows if r['condition']==m])==48
 rng=np.random.default_rng(20270102);draws=rng.integers(0,48,size=(10000,48));summary=[];diffs=[];resources=[]
 by={m:sorted([r for r in rows if r['condition']==m],key=lambda r:r['index']) for m in METHODS}
 thr=np.array([r['success'] for r in by['THR-Full']])
 for m in METHODS:
  rr=by[m];success=np.array([r['success'] for r in rr]);k=int(sum(success));lo,hi=wilson(k,48)
  med=np.array([r['episode_median_decision_ms'] for r in rr]);cost=np.array([r['planning_total_ms'] for r in rr]);allcalls=[x for i in indices for x in raw[i,m]['planning_latency_ms']]
  bootmed=np.quantile(med[draws],.9,axis=1);bootcost=np.median(cost[draws],axis=1)
  summary.append(dict(condition=m,n=48,delivered=k,rate=k/48,rate_ci_low=lo,rate_ci_high=hi,p90_episode_median_decision_ms=float(np.quantile(med,.9)),latency_ci_low=float(np.quantile(bootmed,.025)),latency_ci_high=float(np.quantile(bootmed,.975)),pooled_decision_p90_ms=float(np.quantile(allcalls,.9)),median_episode_planning_ms=float(np.median(cost)),planning_ci_low=float(np.quantile(bootcost,.025)),planning_ci_high=float(np.quantile(bootcost,.975)),median_episode_control_ms=float(np.median([r['control_total_ms'] for r in rr])),guard_hit_episodes=sum(r['guard_hit'] for r in rr),calls=len(allcalls)))
  delta=success-thr;boot=np.mean(delta[draws],axis=1);diffs.append(dict(condition=m,paired_success_difference_vs_THR=float(np.mean(delta)),ci_low=float(np.quantile(boot,.025)),ci_high=float(np.quantile(boot,.975)),method_only=int(sum((success==1)&(thr==0))),thr_only=int(sum((success==0)&(thr==1)))))
  joint=[(a,b) for a,b in zip(rr,by['THR-Full']) if a['success'] and b['success']]
  resources.append(dict(condition=m,joint_success_n=len(joint),median_energy_difference_j=float(np.median([a['energy_j']-b['energy_j'] for a,b in joint])) if joint else None,median_slack_difference_s=float(np.median([a['slack_s']-b['slack_s'] for a,b in joint])) if joint else None))
 out=R/'analysis';out.mkdir(exist_ok=True)
 csvout(out/'episodes.csv',rows);csvout(out/'summary.csv',summary);csvout(out/'paired_success.csv',diffs);csvout(out/'joint_success_resources.csv',resources)
 (out/'summary.json').write_text(json.dumps(dict(independent_inputs=48,cells=336,bootstrap_seed=20270102,bootstrap_samples=10000,summary=summary,paired_success=diffs,joint_success_resources=resources),indent=2)+'\n')
 print(json.dumps(summary,indent=2))
if __name__=='__main__':run()
