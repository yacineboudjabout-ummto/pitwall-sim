"""Lap-by-lap simulation of the whole field, compiled with Numba.

A readable NumPy version lives in tests/unit/reference_engine.py. Both must give the same races.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from numba import njit
from numpy.typing import NDArray

from pitwall.models.laptime import DIRTY_AIR_RANGE_S
from pitwall.models.traffic import ATTACK_RANGE_S
from pitwall.sim.luck import BLOCK, RED, SC, VSC, Block, draw_block
from pitwall.sim.setup import RaceSetup
from pitwall.sim.strategy import MAX_STOPS, CompiledStrategies, Strategy, compile_strategies

F64 = NDArray[np.float64]
I64 = NDArray[np.int64]

# Closest two cars cross the line while racing, and while queueing behind the Safety Car.
RACING_GAP_S = 0.3
QUEUE_GAP_S = 0.8
# Cars catching the queue drive about as fast as under a VSC.
RESTART_GAP_S = 1.0
# A car whose rival behind has just pitted covers if its own stop was due within this many laps.
COVER_WITHIN_LAPS = 10
COVER_GAP_S = 3.5
# Time a crew needs before it can serve the team's second car.
CREW_BUSY_S = 5.0
# Added to the clock of retired cars, so they sort last, earliest retirement at the very end.
OUT = 1.0e7
CACHED_BLOCKS = 32


@dataclass(frozen=True)
class RaceState:
    """The race at the start of a lap, for simulating the rest of it."""

    next_lap: int
    # Per car: seconds behind the leader, tyre, tyre age, and whether it is still running.
    gap: F64
    compound: I64
    age: I64
    running: NDArray[np.bool_]
    # Kind of neutralisation in force on `next_lap`, or None.
    status: str | None = None


@dataclass(frozen=True)
class SimulationResult:
    # (cars, simulations). Retired cars are classified behind the finishers.
    position: NDArray[np.int64]
    # Race time in seconds, NaN for retired cars. Comparable between strategies of one setup.
    time: F64
    stops: NDArray[np.int64]
    # Position at the end of the lap of each car's first stop, 0 if it never stopped.
    rejoin: NDArray[np.int64]

    @property
    def simulations(self) -> int:
        return int(self.position.shape[1])


class Simulator:
    """Runs one race setup. Draws are cached, so comparing strategies is cheap and paired."""

    def __init__(self, setup: RaceSetup, seed: int = 0, state: RaceState | None = None) -> None:
        self.setup = setup
        self.seed = seed
        self.state = state
        self._block = lru_cache(maxsize=CACHED_BLOCKS)(self._draw)

    def _draw(self, index: int) -> Block:
        return draw_block(self.setup, self.seed, index)

    def run(
        self, strategies: Sequence[Strategy], simulations: int = 10_000, first_block: int = 0
    ) -> SimulationResult:
        """Simulate all cars. `simulations` is rounded up to a multiple of BLOCK."""
        if len(strategies) != len(self.setup.cars):
            raise ValueError(f"Need one strategy for each of the {len(self.setup.cars)} cars.")
        if simulations < 1:
            raise ValueError("Run at least one simulation.")
        plan = compile_strategies(strategies)
        blocks = range(first_block, first_block + -(-simulations // BLOCK))
        return join_results(
            [simulate_block(self.setup, plan, self._block(b), self.state) for b in blocks]
        )


def join_results(parts: Sequence[SimulationResult]) -> SimulationResult:
    return SimulationResult(
        position=np.concatenate([p.position for p in parts], axis=1),
        time=np.concatenate([p.time for p in parts], axis=1),
        stops=np.concatenate([p.stops for p in parts], axis=1),
        rejoin=np.concatenate([p.rejoin for p in parts], axis=1),
    )


def simulate_block(
    setup: RaceSetup, plan: CompiledStrategies, luck: Block, state: RaceState | None = None
) -> SimulationResult:
    """Simulate one block of races with the compiled lap loop."""
    cars, size = len(setup.cars), luck.trend.size
    models = setup.models
    base = models.pace.lap(setup.circuit)
    if state is None:
        first = 1
        clock = luck.start_gap - luck.start_gap.min(axis=0)
        compound, age = plan.start, plan.start_age
        running = np.ones(cars, dtype=np.bool_)
    else:
        first = state.next_lap
        clock = np.repeat(np.asarray(state.gap, dtype=np.float64)[:, None], size, axis=1)
        compound, age, running = state.compound, state.age, state.running
    position = np.empty((cars, size), dtype=np.int64)
    time = np.empty((cars, size), dtype=np.float64)
    stops = np.empty((cars, size), dtype=np.int64)
    rejoin = np.empty((cars, size), dtype=np.int64)
    _race_loop(
        setup.laps,
        first,
        base,
        base * max(1.05, models.neutralisation.pace.get("vsc", 1.2)),
        base * max(1.10, models.neutralisation.pace.get("sc", 1.4)),
        np.asarray(models.overtaking.coefficients, dtype=np.float64),
        models.overtaking.circuits.get(setup.circuit, 0.0),
        clock,
        np.asarray(compound, dtype=np.int64),
        np.asarray(age, dtype=np.int64),
        np.asarray(running, dtype=np.bool_),
        _team_mates(setup),
        np.array([setup.time_penalties.get(c.number, 0.0) for c in setup.cars]),
        np.array([setup.slow_first_stop.get(c.number, 0.0) for c in setup.cars]),
        plan.stop_lap,
        plan.stop_compound,
        plan.rule_first,
        plan.rule_last,
        plan.rule_age,
        plan.covers,
        luck.status,
        luck.noise,
        luck.pass_luck,
        luck.pace,
        luck.retire_lap,
        luck.trend,
        luck.dirty_air,
        luck.tyre,
        luck.pit_base,
        luck.pit_ratio,
        luck.pit_delay,
        position,
        time,
        stops,
        rejoin,
    )
    return SimulationResult(position, time, stops, rejoin)


def _team_mates(setup: RaceSetup) -> I64:
    """Index of each car's team mate, or -1."""
    by_team: dict[str, list[int]] = {}
    for i, car in enumerate(setup.cars):
        by_team.setdefault(car.team, []).append(i)
    mates = np.full(len(setup.cars), -1, dtype=np.int64)
    for ids in by_team.values():
        if len(ids) == 2:
            mates[ids[0]], mates[ids[1]] = ids[1], ids[0]
    return mates


@njit(cache=True, nogil=True)
def _sort_cars(order: I64, clock: F64) -> None:
    """Car indices by clock. Insertion sort: short lists, and ties keep the lower index."""
    for i in range(len(order)):
        order[i] = i
    for i in range(1, len(order)):
        car = order[i]
        key = clock[car]
        j = i - 1
        while j >= 0 and clock[order[j]] > key:
            order[j + 1] = order[j]
            j -= 1
        order[j + 1] = car


@njit(cache=True, nogil=True)
def _race_loop(  # type: ignore[no-untyped-def]
    laps, first, base, slow_vsc, slow_sc, attack, circuit_ease, start_clock, start_compound,
    start_age, running, mates, penalties, first_delays, stop_lap, stop_compound, rule_first,
    rule_last, rule_age, covers, statuses, noise, pass_luck, pace, retire_lap, trend, dirty_air,
    tyre, pit_base, pit_ratio, pit_delay, position, time, stops, rejoin,
):  # fmt: skip
    """Drive every simulation from lap `first` to the flag, one race after the other."""
    cars, size = start_clock.shape
    clock = np.empty(cars)
    crossing = np.empty(cars)
    clean = np.empty(cars)
    gap = np.empty(cars)
    visit = np.empty(cars)
    penalty = np.empty(cars)
    compound = np.empty(cars, dtype=np.int64)
    age = np.empty(cars, dtype=np.int64)
    done = np.empty(cars, dtype=np.int64)
    order = np.empty(cars, dtype=np.int64)
    rank = np.empty(cars, dtype=np.int64)
    out = np.empty(cars, dtype=np.bool_)
    box = np.empty(cars, dtype=np.bool_)
    cover = np.empty(cars, dtype=np.bool_)

    for s in range(size):
        for d in range(cars):
            out[d] = not running[d]
            clock[d] = 2 * OUT if out[d] else start_clock[d, s]
            compound[d], age[d], done[d] = start_compound[d], start_age[d], 0
            penalty[d], cover[d], rejoin[d, s] = penalties[d], False, 0

        for lap in range(first, laps + 1):
            status = statuses[lap - 1, s]
            behind_sc = status == SC

            # Decisions use only what is known on this lap: plan, tyre age, track status.
            boxing = False
            for d in range(cars):
                if retire_lap[d, s] == lap - first + 1 and not out[d]:
                    clock[d] = OUT * (2.0 - lap / laps)
                    out[d] = True
                due = stop_lap[d, done[d]]
                wants = False
                if lap < laps and not out[d] and status != RED:
                    wants = due <= lap
                    if (status == VSC or behind_sc) and due < laps:
                        kind = 1 if behind_sc else 0
                        if (
                            rule_first[kind, d] <= lap <= rule_last[kind, d]
                            and age[d] >= rule_age[kind, d]
                        ):
                            wants = True
                    if cover[d] and due - lap <= COVER_WITHIN_LAPS and due < laps:
                        wants = True
                box[d] = wants
                boxing = boxing or wants

            _sort_cars(order, clock)
            # Own pace in clear air, then the cost of following closely.
            for k in range(cars):
                d = order[k]
                gap[k] = 99.0 if k == 0 else clock[d] - clock[order[k - 1]]
                quiet = pace[d, s] + trend[s] * lap + tyre[compound[d], age[d], s]
                clean[k] = quiet
                if status == 0:
                    close = min(max(1.0 - gap[k] / DIRTY_AIR_RANGE_S, 0.0), 1.0)
                    length = base + (quiet + noise[lap - 1, d, s]) + dirty_air[s] * close
                else:
                    # Under a Safety Car this is the pace of cars catching the queue.
                    length = slow_vsc
                crossing[k] = clock[d] + length

            if lap > 1:
                # Front to back: a car that catches another passes it with the fitted chance, or
                # queues behind it. The Safety Car leads its queue. While racing, a car on its
                # way to the pits holds nobody up.
                spacing = QUEUE_GAP_S if behind_sc else RACING_GAP_S
                back = clock[order[0]] + slow_sc - QUEUE_GAP_S if behind_sc else -np.inf
                second, last = back, -1
                for k in range(cars):
                    d = order[k]
                    if box[d] and not behind_sc:
                        continue
                    if crossing[k] >= back + spacing:
                        second, back, last = back, crossing[k], k
                        continue
                    passed = False
                    if k > 0 and last >= 0 and status == 0:
                        advantage = min(max(clean[k - 1] - clean[k], -3.0), 3.0)
                        near = min(max(1.0 - gap[k] / ATTACK_RANGE_S, 0.0), 1.0)
                        score = attack[0] + circuit_ease + attack[1] * advantage + attack[2] * near
                        chance = min(max(float(pass_luck[lap - 1, d, s]), 1e-7), 1 - 1e-7)
                        passed = np.log(chance / (1.0 - chance)) < score
                    if passed:
                        # The overtaken car stays last, and the passer is ahead of it.
                        crossing[k] = max(crossing[k], second + spacing)
                        crossing[last] = max(crossing[last], crossing[k] + spacing)
                        second, back = crossing[k], crossing[last]
                    else:
                        crossing[k] = back + spacing
                        second, back, last = back, crossing[k], k
            for k in range(cars):
                clock[order[k]] = crossing[k]

            if boxing:
                for d in range(cars):
                    if not box[d]:
                        continue
                    nth = min(done[d], MAX_STOPS)
                    lost = max(pit_base[s] * pit_ratio[status, s] + pit_delay[nth, d, s], 1.0)
                    lost += penalty[d] + (first_delays[d] if done[d] == 0 else 0.0)
                    mate = mates[d]
                    if mate >= 0 and box[mate]:
                        # The crew is busy with the team's first car. On a tie, the first wins.
                        lead = clock[d] - clock[mate]
                        if lead > 0 or (lead == 0 and d > mate):
                            lost += max(0.0, CREW_BUSY_S - lead)
                    visit[d] = lost
                for d in range(cars):
                    if box[d]:
                        clock[d] += visit[d]
                        penalty[d] = 0.0

            ranked = False
            for d in range(cars):
                age[d] += 1
                if box[d] or (status == RED and not out[d]):
                    if stop_lap[d, done[d]] < laps:
                        compound[d] = stop_compound[d, done[d]]
                        if box[d] and done[d] == 0:
                            if not ranked:
                                _sort_cars(rank, clock)
                                ranked = True
                            for k in range(cars):
                                if rank[k] == d:
                                    rejoin[d, s] = k + 1
                        done[d] += 1
                    age[d] = 0

            if status == RED:
                _sort_cars(rank, clock)
                front = clock[rank[0]]
                for k in range(cars):
                    if not out[rank[k]]:
                        clock[rank[k]] = front + k * RESTART_GAP_S

            # A car covers when its close follower has just pitted while it stayed out itself.
            for k in range(cars):
                d = order[k]
                cover[d] = (
                    covers[d]
                    and not box[d]
                    and k + 1 < cars
                    and box[order[k + 1]]
                    and gap[k + 1] < COVER_GAP_S
                )

        for d in range(cars):
            if not out[d]:
                clock[d] += penalty[d]
        _sort_cars(order, clock)
        for k in range(cars):
            position[order[k], s] = k + 1
        for d in range(cars):
            time[d, s] = np.nan if out[d] else clock[d]
            stops[d, s] = done[d]
