"""Read-only post-hoc uncertainty for existing fixed-input tail latency."""
from pathlib import Path
import csv, json
import numpy as np
ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / 'evidence/e1_mechanism_timings.csv'
rows = list(csv.DictReader(RAW.open()))
assert len(rows) == 864
methods = ['THR-Windows', 'THR-Direct', 'TD-Astar-Windows', 'TD-Astar-Direct']
print('Raw method identifiers:', sorted({r['method'] for r in rows}))
actual = sorted({r['method'] for r in rows})
# The frozen study names its compiled THR condition THR-Full.
methods[0] = 'THR-Full' if 'THR-Full' in actual else methods[0]
assert set(methods) == set(actual)
bases = sorted({int(r['base']) for r in rows})
assert len(bases) == 24
values = np.empty((4,24,3))
for m,method in enumerate(methods):
 for b,base in enumerate(bases):
  inputs = sorted({int(r['input']) for r in rows if int(r['base'])==base})
  assert len(inputs)==3
  for k,i in enumerate(inputs):
   rs=[r for r in rows if int(r['input'])==i and r['method']==method]
   assert len(rs)==3 and len({r['repetition'] for r in rs})==3
   assert all(r['error']=='' for r in rs)
   values[m,b,k]=np.median([int(r['complete_decide_ns']) for r in rs])/1e6
aggregate = list(csv.DictReader((ROOT/'evidence/e1_mechanism_aggregate.csv').open()))
assert len(aggregate) == 288
for r in aggregate:
 m=methods.index(r['method']);b=bases.index(int(r['base']))
 inputs=sorted({int(x['input']) for x in rows if int(x['base'])==int(r['base'])})
 assert abs(values[m,b,inputs.index(int(r['input']))]-float(r['median_ms'])) < 1e-10
rng = np.random.Generator(np.random.PCG64(771119))
draws = rng.integers(0,24,size=(10000,24))
results=[]
for name,w,d in [('THR',0,1),('TD-A*',2,3)]:
 qw,qd=np.quantile(values[w].ravel(),.9,method='linear'),np.quantile(values[d].ravel(),.9,method='linear')
 bw=np.quantile(values[w,draws,:].reshape(10000,72),.9,axis=1,method='linear')
 bd=np.quantile(values[d,draws,:].reshape(10000,72),.9,axis=1,method='linear')
 lo,hi=np.quantile(bw-bd,[.025,.975],method='linear')
 results.append(dict(searcher=name,p90_windows_ms=float(qw),p90_direct_ms=float(qd),difference_ms=float(qw-qd),ci_low_ms=float(lo),ci_high_ms=float(hi)))
output=dict(label='post-hoc descriptive; existing data only',seed=771119,replicates=10000,clusters=24,inputs=72,timings=864,statistic='p90(Windows) - p90(Direct)',quantile='linear',interval='95% percentile paired base-cluster bootstrap',results=results)
(ROOT/'analysis/tail_cluster_bootstrap.json').write_text(json.dumps(output,indent=2)+'\n')
with (ROOT/'analysis/tail_cluster_bootstrap.csv').open('w') as f:
 writer=csv.DictWriter(f,fieldnames=results[0].keys());writer.writeheader();writer.writerows(results)
print(json.dumps(output,indent=2))
