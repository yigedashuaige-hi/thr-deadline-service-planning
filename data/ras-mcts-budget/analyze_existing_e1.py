"""Read-only paired resource summaries from the original E1 episode table."""
from pathlib import Path
import csv,json,statistics,hashlib
R=Path(__file__).resolve().parent
p=R.parents[1]/'data/e1/episodes.csv'
rows=list(csv.DictReader(p.open()))
by={(int(r['base']),r['method']):r for r in rows if r['suite']=='main' and r['regime']=='default'}
comparisons=[]
for m in ('Forward','BM-MCTS-style','TD-Astar-Windows'):
 pairs=[(by[b,'THR-Full'],by[b,m]) for b in range(576) if by[b,'THR-Full']['success']=='1' and by[b,m]['success']=='1']
 med=lambda fn:statistics.median(fn(a,b) for a,b in pairs)
 comparisons.append(dict(comparator=m,joint_success_n=len(pairs),median_THR_minus_comparator_energy_j=med(lambda a,b:float(a['energy_j'])-float(b['energy_j'])),median_THR_minus_comparator_slack_s=med(lambda a,b:(float(a['deadline_s'])-float(a['delivery_time_s']))-(float(b['deadline_s'])-float(b['delivery_time_s']))),median_THR_minus_comparator_planning_ms=med(lambda a,b:float(a['planning_total_ms'])-float(b['planning_total_ms']))))
out=dict(source='data/e1/episodes.csv',source_sha256=hashlib.sha256(p.read_bytes()).hexdigest(),scope='original E1 main, paired joint-success descriptive medians; no new E1 runs',comparisons=comparisons)
(R/'existing_e1_joint_success.json').write_text(json.dumps(out,indent=2)+'\n')
print(json.dumps(out,indent=2))
