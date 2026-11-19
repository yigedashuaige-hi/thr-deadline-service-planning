"""Registered descriptive mechanisms and public-model math, no planner invocation.

No hidden truth, run/replay or unexecuted-route success credit. Old results stay
unchanged. Ground bound is an optimistic PUBLIC-MODEL path bound, not physical
impossibility or a hazard-feasible route certificate.
"""
import csv,gzip,heapq,json,lzma,pickle,statistics
from collections import Counter,defaultdict
from pathlib import Path
from hybrid_benchmark.contracts import Mode,Point
from planners.thr.graph import RouteGraph,RouteVertex,RouteArc
from planners.thr.model import ExecutionEstimate,nanoseconds
R=Path(__file__).resolve().parent;A=R/'analysis'

def csvout(name,rows):
 with (A/name).open('w',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for row in rows for k in row)));w.writeheader();w.writerows(rows)

def graph_from(manifest):
 d=manifest['route_graph']
 return RouteGraph(tuple(RouteVertex(v['name'],Point(**v['point'])) for v in d['vertices']),
  tuple(RouteArc(a['name'],a['source'],a['target'],tuple(Mode(m) for m in a['modes'])) for a in d['arcs']),d['goal'],d['frame'])

def ground_relaxed(o,graph):
 if o.robot.mode!=Mode.GROUND:return None,'NON_GROUND_ROOT'
 graph,root=graph.anchor(o.robot.pose)
 if root is None:return None,'UNANCHORED'
 model=ExecutionEstimate(o,graph);queue=[(0,root)];best={root:0}
 while queue:
  time,vertex=heapq.heappop(queue)
  if best.get(vertex)!=time:continue
  if vertex=='@delivered':return time,'PUBLIC_MODEL_OPTIMISTIC_TIME_ONLY'
  for edge in model.edges(vertex,Mode.GROUND,o.delivery_hold_s if vertex==root else 0.,(Mode.GROUND,)):
   new=time+nanoseconds(edge.duration_s)
   if new<best.get(edge.target,float('inf')):
    best[edge.target]=new;heapq.heappush(queue,(new,edge.target))
 return None,'NO_GROUND_ROUTE_IN_RELAXED_PUBLIC_GRAPH'

def main():
 rows=list(csv.DictReader((A/'cells.csv').open()));assert len(rows)==4320
 by={(r['base'],r['condition']):r for r in rows};grouped=defaultdict(list)
 for r in rows:grouped[r['base']].append(r)
 out=[];work=defaultdict(Counter);forward_rows=[];counts=Counter()
 for base,rs in sorted(grouped.items()):
  full=by[base,'charged-thr_v3'];ground=by[base,'charged-thr_v3_air_disabled'];forward=by[base,'charged-forward']
  path=Path(full['raw']);m=json.loads((path/'manifest.json').read_text())
  with lzma.open(path/'public_inputs.pkl.xz','rb') as f:public=pickle.load(f)
  with gzip.open(path/'events.jsonl.gz','rt') as f:events=[json.loads(l) for l in f]
  xs=[e['payload'] for e in events if e['event_type']=='execution_result']
  air=any(t['mode']=='AIR' for x in xs for t in x['actual_mode_trace']) and float(full['air_m'])>0
  lower,kind=ground_relaxed(public[0],graph_from(m)) if public else (None,'NO_PUBLIC_DECISION')
  exceeds=None if lower is None or not public else public[0].sim_time+lower/1e9>public[0].mission.deadline_s+1e-7
  flag=('both' if full['success']==ground['success']=='1' else 'full_only' if full['success']=='1' else 'ground_only' if ground['success']=='1' else 'neither')
  counts[full['suite'],flag]+=1
  out.append(dict(base=base,suite=full['suite'],family=full['family'],topology=full['topology'],scale=full['scale'],
   pairing=flag,full_success=full['success'],ground_success=ground['success'],full_reason=full['reason'],ground_reason=ground['reason'],
   full_executed_air=air,full_paid_s=full['paid_s'],ground_paid_s=ground['paid_s'],
   first_full_public_time=public[0].sim_time if public else None,ground_relaxed_duration_ns=lower,ground_bound_scope=kind,
   ground_relaxed_public_completion_exceeds_deadline=exceeds,full_energy_j=full['energy_j'],ground_energy_j=ground['energy_j'],
   full_planning_s=full['planning_s'],ground_planning_s=ground['planning_s'],full_expanded=full['expanded'],ground_expanded=ground['expanded'],
   full_peak_rss_kib=full['peak_rss_kib'],ground_peak_rss_kib=ground['peak_rss_kib']))
  with gzip.open(Path(forward['raw'])/'events.jsonl.gz','rt') as f:fe=[json.loads(l) for l in f]
  ds=[e['payload'] for e in fe if e['event_type']=='planner_decision'];deadline=float(forward['deadline_s'])
  estimates=[(d.get('diagnostics') or {}).get('estimated_delivery_time') for d in ds]
  estimates=[x for x in estimates if x is not None]
  forward_rows.append(dict(base=base,suite=full['suite'],full_success=full['success'],forward_success=forward['success'],
   forward_reason=forward['reason'],first_forward_predicted_delivery=estimates[0] if estimates else None,
   any_forward_predicted_delivery_after_deadline=any(x>deadline+1e-7 for x in estimates),deadline_s=deadline,
   full_paid_s=full['paid_s'],forward_paid_s=forward['paid_s'],forward_raw=forward['raw']))
  for r in rs:
   if 'thr_v3' not in r['condition']:continue
   with gzip.open(Path(r['raw'])/'events.jsonl.gz','rt') as f:es=[json.loads(l) for l in f]
   for e in es:
    if e['event_type']!='planner_decision':continue
    w=(e['payload'].get('diagnostics') or {}).get('search_work') or {}
    for key,value in w.items():work[r['suite'],r['condition']][key]+=value
 csvout('air-mechanisms.csv',out);csvout('forward-mechanisms.csv',forward_rows)
 csvout('v3-work-totals.csv',[dict(suite=s,condition=c,**dict(v)) for (s,c),v in sorted(work.items())])
 endpoint=Counter((r['suite'],r['condition'],r['reason']) for r in rows)
 csvout('all-endpoints.csv',[dict(suite=s,condition=c,reason=e,count=n) for (s,c,e),n in sorted(endpoint.items())])
 note=['# Phase8C version-consistent mechanisms','', 'POSTHOC_DIAGNOSTIC_ONLY. No planner, simulator or hidden truth was queried. All480 bases and4320 outcomes contribute.','',
 '|Stratum|Full vs Ground-only|Bases|','|---|---|---:|']
 for (s,k),n in sorted(counts.items()):note.append(f'|{s}|{k}|{n}|')
 note+=['', 'air-mechanisms.csv records every reverse outcome, actual Air use, paired cost/energy and a hazard-ignoring Ground public-model shortest-time lower bound including SERVICE. A bound exceeding deadline excludes Ground completion only in that public nominal relaxation at that stated initial observation. A loose bound is not a feasible route, and an unexecuted path is not actual success.',
 '', 'Forward has a distinct frozen search implementation as well as lacking the THR deadline certificate. forward-mechanisms.csv records every public predicted delivery beyond deadline and actual dispatch/termination. Such traces support a mechanism account, not an isolated causal estimate of one line of viability logic.',
 '', 'Component tables compare each switch against full under original paid clocks. Counts are events, not disjoint removed states; no-dominance unique_labels counts prefix identities. Reduced bounds may conservatively expose extra horizon UNKNOWN. All compute/fees, graph/forecast and execution perturbation histories remain part of actual closed-loop outcomes.',
 '', 'Whole-process peak RSS includes inputs/forecast/serialization. Paired memory differences cannot isolate planner allocation or distinguish longer successful episodes from retained-memory growth. No memory superiority or hard realtime claim follows from one host realization.']
 (R/'MECHANISM_ANALYSIS.md').write_text('\n'.join(note)+'\n')
 print('DESCRIPTIVE_MECHANISMS_COMPLETE',len(out),'bases; no additional runs')
if __name__=='__main__':main()
