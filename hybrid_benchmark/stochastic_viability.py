"""Phase 3B fixed development states, stochastic oracle and heldout gate."""
import argparse
from dataclasses import asdict
import math
import os
from ._runtime.backend import FastBackend
from ._runtime.viability_oracle import (ModelPrior, UnsupportedBelief, candidate_sequences,
    evaluate_sample, issue_ensemble, outcome_summary, paired_comparison, select_sequence,
    witness_sequence)
from .contracts import MacroSegment, Mode, Point, Status
from .geometry import motion_duration
from .logging import canonical, output_path
from .thr_scenarios import mechanism_scenario, route_graph
from planners.thr import HybridPlanner


SCENARIOS = ("short_ground", "closing_corridor", "fire_airspace", "landing_closes",
             "static_multi_route", "arrival_time_reversal", "cross_modal_restoration")
# Prospective precision rule, no event-driven extension: 95%, worst-case +/- .07.
SAMPLES = math.ceil(1.959963984540054 ** 2 / (4 * 0.07 ** 2))  # 196 per split


def development_states():
    """Rule fixed before outcomes: initial; first GROUND arc for long graphs;
    midpoint-of-ground-speed-envelope delay for every ground viable noisy scene.
    The last is explicitly a structural boundary diagnostic, never sufficient
    on its own to recommend proceeding. Deadlines/physical parameters untouched.
    """
    for name in SCENARIOS:
        scenario = mechanism_scenario(name)
        backend = FastBackend(scenario, "phase3b-" + name)
        observation = backend.observe()
        graph = route_graph(observation, multi_route=scenario.mission.delivery_target.x > 6)
        prior = ModelPrior(scenario.hazard, scenario.robot)
        yield name + "/initial", observation, prior, graph, "initial"
        if scenario.mission.delivery_target.x > 6:
            backend.execute_segment(MacroSegment("dev-prefix", Mode.GROUND,
                (scenario.mission.start, graph.point("fork")), scenario.mission.deadline_s,
                observation.forecast.issue_time))
            yield name + "/prefix", backend.observe(), prior, graph, "first_ground_arc"
        if scenario.robot.ground_speed_noise > 0:
            ground = HybridPlanner(modes=(Mode.GROUND,)).plan(observation, graph)
            if ground.steps:
                optimistic = sum(motion_duration(e.edge.occupancy[0].point.distance(e.edge.occupancy[-1].point),
                    scenario.robot.ground_speed_mps, scenario.robot.ground_accel_mps2)
                    if e.edge.kind == "MOVE" else e.edge.duration_s for e in ground.steps)
                delay = scenario.mission.deadline_s - (ground.delivery_time + optimistic) / 2
                if delay > 0:
                    backend = FastBackend(scenario, "phase3b-" + name + "-slack-boundary")
                    backend.execute_segment(MacroSegment("structural-delay", Mode.GROUND,
                        (scenario.mission.start,), delay, 0, hold_duration_s=delay))
                    yield name + "/slack_boundary", backend.observe(), prior, graph, "ground_envelope_midpoint"


def deterministic_prior(prior):
    return (prior.robot.ground_speed_noise == 0 and prior.robot.transition_failure_probability == 0
            and all(not (r.fire_growth_per_s > 0 and prior.hazard.fire_growth_noise > 0)
                    and r.collapse_probability_per_tick in (0, 1) for r in prior.hazard.regions))


def score_split(observation, prior, graph, sequences, split, count, stream, state):
    ensemble = issue_ensemble(observation, prior, sequences, split=split, count=count)
    scores = {sequence.name: [] for sequence in sequences}
    exact = deterministic_prior(prior)
    exact_results = None
    for replicate, sample in enumerate(ensemble):
        if exact_results is None or not exact:
            results = evaluate_sample(observation, prior, graph, sequences, sample)
            if exact:
                exact_results = results
        else:
            results = exact_results
        for name, outcome in results.items():
            scores[name].append(outcome)
            stream.write(canonical(dict(state=state, split=split, replicate=replicate,
                                       sequence=name, outcome=asdict(outcome),
                                       deterministic_point_mass=exact)) + "\n")
        if (replicate + 1) % 49 == 0:
            print(state, split, str(replicate + 1) + "/" + str(count), flush=True)
    return scores


def first_action(sequence):
    return None if sequence is None else sequence.steps[0].key


def run_gate(output, count=SAMPLES):
    path = output_path(output)
    path.mkdir(mode=0o700, parents=True, exist_ok=False)
    summary = dict(purpose="phase3b_development_only", samples_per_split=count,
        ci="individual Wilson 95%; prospective worst-case +/-0.07 at n=196",
        selection="paired exact tests with all-pair Bonferroni; energy for unresolved ties",
        belief_scope="known current latent state only; forecast scalar/current posterior unsupported",
        states={})
    fd = os.open(path / "outcomes.jsonl", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        for name, observation, prior, graph, rule in development_states():
            print("State", name, "t=" + str(observation.sim_time), flush=True)
            thr = HybridPlanner().plan(observation, graph)
            graph, candidates = candidate_sequences(observation, graph)
            witness = witness_sequence(thr)
            if witness and witness not in candidates:
                candidates += (witness,)  # Never omit the actual THR comparator.
            state = dict(rule=rule, sim_time=observation.sim_time, forecast_id=observation.forecast.forecast_id,
                         thr_status=thr.status.value, thr_sequence=witness.name if witness else None,
                         thr_first_action=first_action(witness), thr_slack_s=thr.slack_s,
                         candidate_count=len(candidates), deterministic_point_mass=deterministic_prior(prior))
            summary["states"][name] = state
            try:
                selection = score_split(observation, prior, graph, candidates, "selection", count, stream, name)
            except UnsupportedBelief as exc:
                state.update(supported=False, blocker=str(exc))
                continue
            selected, ties = select_sequence(selection)
            chosen = next((u for u in candidates if u.name == selected), None)
            state.update(supported=True, oracle_sequence=selected, oracle_first_action=first_action(chosen),
                         probability_unresolved_ties=ties,
                         selection={key: outcome_summary(rows) for key, rows in selection.items()})
            # No success in selection: validate absence on all fixed candidates.
            # Otherwise heldout evaluates only frozen chosen U and THR witness.
            heldout_candidates = tuple(u for u in candidates if u.name in {selected, witness.name if witness else None})
            if not heldout_candidates:
                heldout_candidates = candidates
            heldout = score_split(observation, prior, graph, heldout_candidates, "heldout", count, stream, name)
            state["heldout"] = {key: outcome_summary(rows) for key, rows in heldout.items()}
            state["sequence_disagreement"] = selected != state["thr_sequence"]
            state["first_action_disagreement"] = first_action(chosen) != first_action(witness)
            if selected and witness:
                state["selection_paired_vs_thr"] = paired_comparison(selection[selected], selection[witness.name])
                state["heldout_paired_vs_thr"] = paired_comparison(heldout[selected], heldout[witness.name])
            print(name, "THR", thr.status.value, "Oracle", selected, flush=True)
    fd = os.open(path / "summary.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        stream.write(canonical(summary) + "\n")
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    run_gate(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
