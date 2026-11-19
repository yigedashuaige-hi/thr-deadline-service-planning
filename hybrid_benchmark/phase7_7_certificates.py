"""Independent, read-only constraint-relaxation diagnostics, never a policy."""
import argparse
from collections import Counter
from dataclasses import replace
import gzip
import heapq
import itertools
import math
import pickle
from .contracts import HazardEstimate, Mode
from .logging import canonical, output_path
from .phase6_runner import _save
from .phase7_7_sets import ROOT
from .phase7_7_statistics import load_complete
from .planning_budget import PlanningTimeout, planning_budget
from planners.thr.model import EPS, ExecutionEstimate, nanoseconds
from planners.thr_v2.windows import SafeWindowOccupancy

AXES = ("deadline_service","ground_hazard","air_move_hazard","transition_window","battery_reserve")


class FeasibilityDiagnostic:
    """Boolean labels + exact-state min-energy dominance, independent of THR.

    Shared occupancy compiler evaluates the frozen physical predicate only.
    Scalar static lower bounds and relaxation queries produce no action/witness.
    """
    def __init__(self, observation, graph):
        self.o = observation
        self.graph, self.root = graph.anchor(observation.robot.pose)
        self.model = ExecutionEstimate(observation,self.graph)
        frame = tuple(HazardEstimate(0,0,0,0) for _ in observation.forecast.frames[0])
        clear = replace(observation.forecast,frames=(frame,)*len(observation.forecast.frames))
        self.actual = SafeWindowOccupancy(observation)
        self.clear = SafeWindowOccupancy(replace(observation,forecast=clear))
        self.static_edges = {}
        for v in self.graph.vertices:
            for mode in Mode:
                hold = observation.delivery_hold_s if (v.name,mode)==(self.root,observation.robot.mode) else 0.
                self.static_edges[v.name,mode] = tuple(e for e in self.model.edges(v.name,mode,hold)
                    if self.clear.feasible(e,observation.sim_time) is True)
        self.bounds = {field:self._bounds(field) for field in ("duration_s","energy_j")}

    def _bounds(self, field):
        reverse = {s:[] for s in self.static_edges}
        reverse["@delivered",Mode.GROUND] = []
        for state,edges in self.static_edges.items():
            for e in edges:
                reverse[e.target,e.to_mode].append((state,getattr(e,field)))
        target = ("@delivered",Mode.GROUND)
        best,queue = {target:0.},[(0.,*target)]
        while queue:
            value,v,mode = heapq.heappop(queue)
            if value!=best[v,mode]:
                continue
            for state,cost in reverse[v,mode]:
                candidate = value+cost
                if candidate<best.get(state,math.inf):
                    best[state]=candidate
                    heapq.heappush(queue,(candidate,*state))
        return best

    def reachable(self, relaxed=()):
        o,model = self.o,self.model
        if self.root is None:
            return dict(status="DIAGNOSTIC_UNKNOWN",reason="no_anchor")
        relaxed = set(relaxed)
        deadline = o.forecast.valid_times[-1] if "deadline_service" in relaxed else o.mission.deadline_s
        budget = math.inf if "battery_reserve" in relaxed else o.robot.energy_remaining_j-model.cap.energy_reserve_j
        start = (self.root,o.robot.mode,nanoseconds(o.sim_time))
        queue,best = [(start[2],0.,0,start)],{start:0.}
        serial = itertools.count(1)
        expanded,uncertain = 0,False
        try:
            with planning_budget(10):
                while queue:
                    tick,energy,_,state = heapq.heappop(queue)
                    if energy>best[state]+EPS:
                        continue
                    expanded += 1
                    if expanded>100000:
                        return dict(status="DIAGNOSTIC_UNKNOWN",reason="analyzer_state_cap",expanded=expanded)
                    v,mode,_ = state
                    departure = tick/1e9
                    if departure+self.bounds["duration_s"].get((v,mode),math.inf)>deadline+EPS:
                        continue
                    if energy+self.bounds["energy_j"].get((v,mode),math.inf)>budget+EPS:
                        continue
                    for e in self.static_edges[v,mode]:
                        arrival = tick+nanoseconds(e.duration_s)
                        spent = energy+e.energy_j
                        if arrival/1e9>deadline+EPS or spent>budget+EPS:
                            continue
                        clear = ((e.site_check and "transition_window" in relaxed) or
                            (not e.site_check and e.to_mode==Mode.GROUND and "ground_hazard" in relaxed) or
                            (e.kind=="MOVE" and e.to_mode==Mode.AIR and "air_move_hazard" in relaxed))
                        feasible = (self.clear if clear else self.actual).feasible(e,departure)
                        if feasible is None:
                            uncertain = True
                            continue
                        if not feasible:
                            continue
                        if e.kind=="SERVICE":
                            return dict(status="REACHABLE",expanded=expanded)
                        key = (e.target,e.to_mode,arrival)
                        if spent>=best.get(key,math.inf)-EPS:
                            continue
                        best[key]=spent
                        heapq.heappush(queue,(arrival,spent,next(serial),key))
        except PlanningTimeout:
            return dict(status="DIAGNOSTIC_UNKNOWN",reason="analyzer_wall_cap",expanded=expanded)
        return dict(status="DIAGNOSTIC_UNKNOWN" if uncertain else "CERTIFIED_INFEASIBLE_IN_MODEL",expanded=expanded)

    def classify(self):
        o = self.o
        root = (self.root,o.robot.mode)
        duration = self.bounds["duration_s"].get(root,math.inf)
        energy = self.bounds["energy_j"].get(root,math.inf)
        out = dict(static_min_duration_s=duration if math.isfinite(duration) else None,
                   static_min_energy_j=energy if math.isfinite(energy) else None,queries={})
        if not math.isfinite(duration):
            cause = "static_graph_legal_site_connectivity"
        elif o.sim_time+duration>o.mission.deadline_s+EPS:
            cause = "deadline_service"
        elif energy>o.robot.energy_remaining_j-self.model.cap.energy_reserve_j+EPS:
            cause = "battery_reserve"
        else:
            base = out["queries"]["original"] = self.reachable()
            if base["status"]!="CERTIFIED_INFEASIBLE_IN_MODEL":
                return dict(out,cause="diagnostic_unresolved",reason="original_query_"+base["status"])
            for axis in AXES:
                out["queries"][axis] = self.reachable((axis,))
            restored = [axis for axis in AXES if out["queries"][axis]["status"]=="REACHABLE"]
            if restored:
                cause = restored[0] if len(restored)==1 else "multiple_alternative_binding_causes"
                out["restoring_single_axes"] = restored
                out["unresolved_tests"] = [a for a in AXES if out["queries"][a]["status"]=="DIAGNOSTIC_UNKNOWN"]
            else:
                for pair in itertools.combinations(AXES,2):
                    out["queries"]["+".join(pair)] = self.reachable(pair)
                pairs = [k for k,v in out["queries"].items() if "+" in k and v["status"]=="REACHABLE"]
                out["restoring_pairs"] = pairs
                if pairs:
                    cause = "multiple_constraints_jointly_binding"
                else:
                    out["queries"]["all_five"] = self.reachable(AXES)
                    cause = "multiple_constraints_jointly_binding" if out["queries"]["all_five"]["status"]=="REACHABLE" else "diagnostic_unresolved"
                out["unresolved_tests"] = [k for k,v in out["queries"].items() if v["status"]=="DIAGNOSTIC_UNKNOWN"]
                # A timed-out single relaxation might itself restore a route;
                # therefore no joint-binding claim follows from a restored pair.
                if any(out["queries"][a]["status"]=="DIAGNOSTIC_UNKNOWN" for a in AXES):
                    cause = "diagnostic_unresolved"
        return dict(out,cause=cause)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("analyze",))
    parser.parse_args()
    rows = load_complete()
    cases = []
    # Same public inputs share a result across identical budget/method conditions.
    cache = {}
    for row in rows:
        if not row["method"].startswith("thr_v2") or row["termination"]!="NOT_VIABLE":
            continue
        from pathlib import Path
        path = Path(row["path"])
        with gzip.open(path / "public_inputs.pkl.gz","rb") as stream:
            calls = pickle.load(stream)  # trusted local public-only artifacts
        observation,graph,_ = calls[-1]
        key = (row["base_id"],row["deadline_factor"],row["hazard_factor"],observation.sim_time,observation.forecast.forecast_id,
               observation.robot.pose,observation.robot.mode,observation.robot.energy_remaining_j,observation.delivery_hold_s)
        if key not in cache:
            cache[key] = FeasibilityDiagnostic(observation,graph).classify()
        case = dict(instance_id=row["instance_id"],base_id=row["base_id"],suite=row["suite"],method=row["method"],
            family=row["family"],topology=row["topology"],scale=row["scale"],deadline_factor=row["deadline_factor"],
            hazard_factor=row["hazard_factor"],observation_time=observation.sim_time,issued_forecast_id=observation.forecast.forecast_id,
            planner_reason=row["termination_reason"],**cache[key])
        cases.append(case)
        print(canonical(dict(completed=len(cases),entry=row["instance_id"],method=row["method"],cause=case["cause"])),flush=True)
    _save(output_path(ROOT) / "certificates.json",dict(label="read_only_exploratory_constraint_diagnostic",cases=cases,
        cause_counts=dict(Counter(c["cause"] for c in cases)),distinct_observation_queries=len(cache)))


if __name__ == "__main__":
    main()
