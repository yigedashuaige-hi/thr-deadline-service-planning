"""Computation-charged FAST, independent runner; simulation engine CPU is not mission time.

Measured control-side preparation, observation/forecast access, complete decide,
and dispatch work are stationary holds. Integrator/hazard/forecast engine CPU and
logging/serialization are experiment infrastructure, recorded separately, not
physical control costs. No HF admission/contact/controller times are imported.
"""
from dataclasses import asdict, replace
import time
from ._runtime.backend import FastBackend
from .benchmark_metrics import Termination, summarize
from .benchmark_runner import PlannerDecision, DecisionStatus, PlanningDiagnostics
from .benchmark_generator import generate
from .contracts import Mode
from .logging import EpisodeLogger
from .planning_budget import planning_budget, PlanningTimeout
from planners.thr.model import ExecutionEstimate, ForecastOccupancy

class ChargedBackend(FastBackend):
    def pay(self, ns):
        if type(ns) is not int or ns < 0:
            raise ValueError('Nonnegative integer ns required')
        before = self._state
        end = round(before.sim_time+ns/1e9,9)
        exposure = 0.
        self._segment_issues = []
        while self._state.sim_time < end-0.5e-9:
            s = self._state
            # Compute holds never substitute for committed SERVICE or motion.
            # _step advances truth/forecast at the original integration cadence.
            dt = min(self._scenario.robot.integration_step_s,end-s.sim_time)
            power = self._scenario.robot.ground_power_w if s.mode==Mode.GROUND else self._scenario.robot.air_power_w
            ok,reason,e = self._step(s.pose,0.,s.mode,dt,power,self._scenario.robot.footprint_m)
            exposure += e
            current = self._state
            status = current.mission_status
            failure = current.mission_failure
            if status=='SUCCEEDED' and s.mission_status!='SUCCEEDED':
                status,failure = s.mission_status,s.mission_failure
            self._state = replace(current,delivery_hold_s=s.delivery_hold_s,
                delivery_time=s.delivery_time,mission_status=status,mission_failure=failure)
            self._limits(float('inf'))
        return dict(start=before.sim_time,end=self._state.sim_time,paid_ns=ns,
            energy_j=before.energy_j-self._state.energy_j,exposure_s=exposure,
            forecast_issues=tuple(asdict(issue) for issue in self._segment_issues))


def dispatch_edges(observation,graph,macro):
    """Only public current inputs, same edge/transition/service semantics for all."""
    graph,root=graph.anchor(observation.robot.pose)
    if root is None: return None,'robot_not_on_route_graph'
    model=ExecutionEstimate(observation,graph)
    mode=observation.robot.mode
    target_mode=macro.desired_mode
    edges=[]
    if mode!=target_mode:
        e=next((e for e in model.edges(root,mode) if e.kind in ('TAKEOFF','LAND') and e.to_mode==target_mode),None)
        if e is None: return None,'transition_missing'
        edges.append(e);root=e.target;mode=target_mode
    for point in macro.route[1:]:
        e=next((e for e in model.edges(root,mode) if e.kind=='MOVE' and model.position(e.target,mode).distance(point)<1e-7),None)
        if e is None: return None,'macro_not_on_public_graph'
        edges.append(e);root=e.target
    if mode==Mode.GROUND and model.position(root,mode).distance(observation.mission.delivery_target)<=observation.mission.delivery_radius_m:
        service=next((e for e in model.edges(root,mode,observation.delivery_hold_s) if e.kind=='SERVICE'),None)
        if service: edges.append(service)
    return tuple(edges),None


def dispatch_check(observation,edges):
    if observation.mission_status!='ACTIVE': return observation.mission_status.lower()
    if edges is None: return 'public_macro_unresolved'
    now=observation.sim_time
    if now+sum(e.duration_s for e in edges)>observation.mission.deadline_s+1e-7:
        return 'dispatch_deadline'
    if sum(e.energy_j for e in edges)>observation.robot.energy_remaining_j-observation.backend_capabilities.energy_reserve_j+1e-7:
        return 'dispatch_energy'
    evaluator=ForecastOccupancy(observation)
    for e in edges:
        valid=evaluator.feasible(e,now)
        if valid is not True: return 'dispatch_forecast_unknown' if valid is None else 'dispatch_forecast_unsafe'
        now+=e.duration_s
    return None


def departure_certificate(o,edges):
    from planners.thr_v2.windows import SafeWindowOccupancy, intersect
    from planners.thr.model import nanoseconds
    evaluator=SafeWindowOccupancy(o)
    allowed=((nanoseconds(o.forecast.issue_time),nanoseconds(min(o.mission.deadline_s,o.forecast.valid_times[-1])-sum(e.duration_s for e in edges))),)
    critical=set();offset=0.
    for e in edges:
        w=evaluator._build(e)
        shift=nanoseconds(offset)
        allowed=intersect(allowed,tuple((a-shift,b-shift) for a,b in w.intervals))
        critical.update(t-shift for t in w.critical_ticks)
        offset=round(offset+e.duration_s,9)
    return dict(intervals=allowed,critical=critical,energy=sum(e.energy_j for e in edges),duration=offset,issue=o.forecast.issue_time,horizon=o.forecast.valid_times[-1])


def certificate_guard(o,c):
    # Atomic dispatch linearization: scalar membership/bookkeeping is excluded
    # measurement overhead, like perf_counter/logging, in BOTH clock conditions.
    if o.mission_status!='ACTIVE': return 'dispatch_'+o.mission_status.lower()
    if o.sim_time+c['duration']>o.mission.deadline_s+1e-7:return 'dispatch_deadline'
    if o.robot.energy_remaining_j-o.backend_capabilities.energy_reserve_j+1e-7<c['energy']:return 'dispatch_energy'
    if o.sim_time<c['issue']-1e-7 or o.sim_time+c['duration']>c['horizon']+1e-7:return 'dispatch_forecast_unknown'
    tick=round(o.sim_time*1e9)
    if tick in c['critical']:return 'dispatch_boundary_unknown'
    return None if any(a<=tick<=b for a,b in c['intervals']) else 'dispatch_forecast_unsafe_or_uncovered'


def run(entry,condition,output):
    from .temporal_study import planner
    clock,method=condition.split('-',1)
    charged=clock=='charged'
    started=time.perf_counter_ns()
    backend=None
    try:
        g=generate(entry)
        backend=ChargedBackend(g.scenario,'cde-episode')
        p=planner(method)
    except BaseException as exc:
        import json
        from pathlib import Path
        ns=time.perf_counter_ns()-started
        path=Path(output);path.mkdir(parents=True,exist_ok=False)
        applied=backend.pay(ns) if backend is not None and charged else None
        with (path/'setup-failure.json').open('x') as f:
            json.dump(dict(entry=asdict(entry),condition=condition,category='PREPARATION',
                measured_ns=ns,paid_ns=(ns if charged else 0) if backend is not None else None,
                measured_unapplied_ns=ns if backend is None else 0,
                applied=applied,mission_elapsed_s=backend.observe().sim_time if backend is not None else None,
                status='INFRASTRUCTURE_FAILURE_NO_VALID_EXECUTION_STATE',
                error=f'{type(exc).__name__}: {exc}'),f)
        raise
    preparation_ns=time.perf_counter_ns()-started
    logger=EpisodeLogger(output,dict(study='paper1-independent-temporal-v1',
        condition=condition,registry_entry=asdict(entry),config=asdict(g.scenario),
        route_graph=asdict(g.graph),planner_configuration=asdict(p.configuration),
        charged=charged,clock_contract='cc-fast-control-wall-v1',
        preparation_ns=preparation_ns),'cde-episode')
    fees=[];latency=[];work=[];public_inputs=[];fee_energy=fee_exposure=0.
    term=Termination.MACRO_LIMIT;reason='macro_budget'
    def pay(category,ns,index):
        nonlocal fee_energy,fee_exposure
        before=backend.observe().sim_time
        event=backend.pay(ns) if charged else dict(start=before,end=before,paid_ns=0,energy_j=0.,exposure_s=0.,forecast_issues=())
        fee_energy+=event['energy_j'];fee_exposure+=event['exposure_s']
        event.update(category=category,measured_ns=ns,index=index,clock=clock)
        fees.append(event);logger.record('fee',event['end'],event)
    try:
        logger.record('initial_observation',0.,dict(forecast_id=backend.observe().forecast.forecast_id,issue_time=backend.observe().forecast.issue_time))
        pay('PREPARATION',preparation_ns,-1)
        for i in range(64):
            started=time.perf_counter_ns();o=backend.observe()
            access_ns=time.perf_counter_ns()-started
            pay('FORECAST_ACCESS',access_ns,i)
            o=backend.observe()
            if o.mission_status!='ACTIVE':
                term=Termination.DEADLINE_EXPIRED if o.sim_time>=o.mission.deadline_s else Termination.EXECUTION_FAILURE
                reason=backend._state.mission_failure or 'fee_hold_failure';break
            public_inputs.append(o)
            logger.record('observation',o.sim_time,dict(robot=asdict(o.robot),forecast_id=o.forecast.forecast_id,issue_time=o.forecast.issue_time,deadline=o.mission.deadline_s))
            started=time.perf_counter_ns()
            try:
                with planning_budget(): d=p.decide(o,g.graph,f'macro-{i}')
            except PlanningTimeout:
                d=PlannerDecision(DecisionStatus.UNKNOWN,None,'planning_wall_time_cap',PlanningDiagnostics(expanded_states=None,budget_exhausted=True))
            except BaseException:
                pay('PLANNING',time.perf_counter_ns()-started,i)
                raise
            ns=time.perf_counter_ns()-started
            latency.append(ns/1e6);work.append(asdict(d.diagnostics) if d.diagnostics else None)
            logger.record('planner_decision',o.sim_time,d)
            pay('PLANNING',ns,i)
            o=backend.observe()
            if o.mission_status!='ACTIVE':
                term=Termination.DEADLINE_EXPIRED if o.sim_time>=o.mission.deadline_s else Termination.EXECUTION_FAILURE
                reason=backend._state.mission_failure or 'planning_hold_failure';break
            if d.status!=DecisionStatus.ACTION:
                term={DecisionStatus.UNKNOWN:Termination.UNKNOWN,DecisionStatus.NOT_VIABLE:Termination.NOT_VIABLE,DecisionStatus.STOP:Termination.PLANNER_STOP}[d.status]
                reason=d.reason;break
            if charged:
                # Compile a shared public departure certificate; all expensive
                # work is measured and paid before the atomic membership guard.
                # A forecast replaced while paying invalidates this certificate.
                error=None
                for attempt in range(32):
                    before=backend.observe()
                    started=time.perf_counter_ns()
                    try:
                        edges,error=dispatch_edges(before,g.graph,d.macro)
                        cert=None if error else departure_certificate(before,edges)
                    finally:
                        pay('DISPATCH',time.perf_counter_ns()-started,i)
                    after=backend.observe()
                    if error: break
                    if before.forecast.forecast_id!=after.forecast.forecast_id:
                        continue
                    error=certificate_guard(after,cert)
                    break
                else: error='dispatch_forecast_churn_unknown'
                logger.record('dispatch',backend.observe().sim_time,dict(reason=error,forecast_id=backend.observe().forecast.forecast_id,
                    departure=backend.observe().sim_time,nominal_duration=sum(e.duration_s for e in edges) if edges else None))
                if error:
                    term=Termination.DEADLINE_EXPIRED if 'deadline' in error else Termination.UNKNOWN if 'unknown' in error else Termination.EXECUTION_FAILURE
                    reason=error;break
            result=backend.execute_segment(d.macro)
            logger.record('execution_result',result.end_time,result)
            if result.failure_reason:
                reason=result.failure_reason
                term=Termination.DEADLINE_EXPIRED if reason=='deadline' else Termination.ENERGY_EXHAUSTED if reason=='energy_reserve_exhausted' else Termination.EXECUTION_FAILURE
                break
        o=backend.observe()
        if o.mission_status=='ACTIVE':backend.stop();o=backend.observe()
        metrics=summarize(o,tuple(latency),term,reason)
        summary=dict(asdict(metrics),planning_work=work,condition=condition,
            fee_events=fees,total_measured_fee_ns=sum(f['measured_ns'] for f in fees),
            total_paid_fee_ns=sum(f['paid_ns'] for f in fees),fee_energy_j=fee_energy,
            energy_used_j=metrics.energy_used_j+fee_energy,hazard_exposure_s=metrics.hazard_exposure_s+fee_exposure)
        import gzip,pickle
        from pathlib import Path
        with gzip.open(Path(output)/'public_inputs.pkl.gz','xb') as f:
            pickle.dump(public_inputs,f,protocol=4)
        logger.finish(summary)
        return summary
    except BaseException as exc:
        logger.record('exception',backend.observe().sim_time,dict(type=type(exc).__name__,error=str(exc)))
        # Persist public decision inputs before propagating any abort.
        import gzip,pickle
        from pathlib import Path
        path=Path(output)/'public_inputs.pkl.gz'
        if not path.exists():
            with gzip.open(path,'xb') as stream:pickle.dump(public_inputs,stream,protocol=4)
        raise
    finally:logger.close()
