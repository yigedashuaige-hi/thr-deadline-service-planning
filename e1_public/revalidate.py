"""Read-only development-public-input check of final interfaces, not new episodes."""
import json,lzma,pickle,time
from pathlib import Path
from . import ROOT
from .design import entries,generate
from .methods import Method
from hybrid_benchmark.planning_budget import planning_budget,PlanningTimeout
R=Path(ROOT)
def run():
    rows=[];n=0
    # Every issued decision observation exposed in development full THR cells;
    # no formal input, truth callback or mission execution is used.
    batch=json.loads((R/'development-v2/batch.json').read_text())
    combined=[(R/'development-v2'/f'{i:04d}',job) for i,job in enumerate(batch['jobs'][:32])]
    continuation=json.loads((R/'development-v2b/batch.json').read_text())
    combined += [(R/'development-v2b'/f'{i:04d}',job) for i,job in enumerate(continuation['jobs'])]
    for path,job in combined:
        if job['method']!='THR-Full':continue
        g=generate(entries('development-v2')[job['base']])
        with lzma.open(path/'public_inputs.pkl.xz','rb') as f:observations=pickle.load(f)
        for j,o in enumerate(observations):
            for a,b in [('THR-Full','THR-Direct'),('TD-Astar-Windows','TD-Astar-Direct')]:
                p,q=Method(a),Method(b)
                with planning_budget():d=p.decide(o,g.graph,'read-only-revalidation')
                with planning_budget():e=q.decide(o,g.graph,'read-only-revalidation')
                assert p.signature(d)==q.signature(e),(job['base'],j,a)
                n+=1
            rows.append(dict(base=job['base'],decision=j,forecast_id=o.forecast.forecast_id,time=o.sim_time,all_pairs_identical=True))
    result=dict(status='PASSED',public_observations=len(rows),within_searcher_pairs=n,new_mission_episodes=0,formal_inputs=0,details=rows)
    (R/'development-fixed-input-revalidation.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps({k:v for k,v in result.items() if k!='details'}),flush=True)
if __name__=='__main__':run()
