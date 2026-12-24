"""The simulator written with NumPy arrays only: slower, but easy to read.

The compiled engine must reproduce it race by race. See test_engine_matches_reference.
"""

from collections.abc import Sequence

import numpy as np
from numpy.typing import NDArray

from pitwall.models.laptime import DIRTY_AIR_RANGE_S
from pitwall.models.traffic import ATTACK_RANGE_S
from pitwall.sim.engine import (
    COVER_GAP_S,
    COVER_WITHIN_LAPS,
    CREW_BUSY_S,
    OUT,
    QUEUE_GAP_S,
    RACING_GAP_S,
    RESTART_GAP_S,
    RaceState,
    SimulationResult,
)
from pitwall.sim.luck import RED, SC, VSC, Block
from pitwall.sim.setup import RaceSetup
from pitwall.sim.strategy import MAX_STOPS, CompiledStrategies

F64 = NDArray[np.float64]
I64 = NDArray[np.int64]


def simulate_block(
    setup: RaceSetup, plan: CompiledStrategies, luck: Block, state: RaceState | None = None
) -> SimulationResult:
    laps, cars, size = setup.laps, len(setup.cars), luck.trend.size
    models = setup.models
    base = models.pace.lap(setup.circuit)
    slow_vsc = base * max(1.05, models.neutralisation.pace.get("vsc", 1.2))
    slow_sc = base * max(1.10, models.neutralisation.pace.get("sc", 1.4))
    attack = models.overtaking.coefficients
    circuit_ease = models.overtaking.circuits.get(setup.circuit, 0.0)
    mates = _team_mates(setup)
    row = np.arange(cars)[:, None]
    sims = np.arange(size)[None, :]

    pending = np.array([setup.time_penalties.get(c.number, 0.0) for c in setup.cars])
    penalty = np.repeat(pending[:, None], size, axis=1)
    first_delay = np.array([setup.slow_first_stop.get(c.number, 0.0) for c in setup.cars])[:, None]

    done = np.zeros((cars, size), dtype=np.int64)
    rejoin = np.zeros((cars, size), dtype=np.int64)
    out = np.zeros((cars, size), dtype=bool)
    cover = np.zeros((cars, size), dtype=bool)
    if state is None:
        first = 1
        clock = luck.start_gap - luck.start_gap.min(axis=0)
        compound = np.repeat(plan.start[:, None], size, axis=1)
        age = np.repeat(plan.start_age[:, None], size, axis=1)
    else:
        first = state.next_lap
        clock = np.repeat(state.gap[:, None], size, axis=1)
        compound = np.repeat(state.compound[:, None], size, axis=1)
        age = np.repeat(state.age[:, None], size, axis=1)
        out |= ~state.running[:, None]
        clock = np.where(out, 2 * OUT, clock)

    for lap in range(first, laps + 1):
        status = luck.status[lap - 1]
        # The start of lap 1 is the start of the race, so nobody can retire before it.
        failing = (luck.retire_lap == lap - first + 1) & ~out
        if failing.any():
            clock = np.where(failing, OUT * (2.0 - lap / laps), clock)
            out |= failing

        # Decisions use only what is known on this lap: plan, tyre age, track status.
        due = np.take_along_axis(plan.stop_lap, done, axis=1)
        if lap < laps:
            box = due <= lap
            for kind, code in enumerate((VSC, SC)):
                neutral = status == code
                if neutral.any():
                    allowed = (lap >= plan.rule_first[kind]) & (lap <= plan.rule_last[kind])
                    fits = allowed[:, None] & (age >= plan.rule_age[kind][:, None])
                    box |= neutral & fits & (due < laps)
            box |= cover & (due - lap <= COVER_WITHIN_LAPS) & (due < laps)
            box &= ~out & (status != RED)
        else:
            box = np.zeros_like(out)

        order = np.argsort(clock, axis=0, kind="stable")
        ahead = np.take_along_axis(clock, order, axis=0)
        gap = np.empty_like(ahead)
        gap[0] = 99.0
        np.subtract(ahead[1:], ahead[:-1], out=gap[1:])

        # Own pace in clear air, then the cost of following closely.
        own = luck.pace + luck.trend * lap + luck.noise[lap - 1] + luck.tyre[compound, age, sims]
        pace = np.take_along_axis(own, order, axis=0)
        boxing = np.take_along_axis(box, order, axis=0)
        close = np.clip(1.0 - gap / DIRTY_AIR_RANGE_S, 0.0, 1.0)
        racing = (status == 0) & (lap > 1)
        # Under a Safety Car this is the pace of cars catching the queue. The queue itself is
        # held back in _run_lap.
        length = np.where(status == 0, base + pace + luck.dirty_air * close, slow_vsc)
        clean = pace - np.take_along_axis(luck.noise[lap - 1], order, axis=0)
        crossing = _run_lap(
            ahead,
            length,
            gap,
            clean,
            boxing,
            np.take_along_axis(luck.pass_luck[lap - 1], order, axis=0),
            racing,
            status,
            slow_sc,
            attack,
            circuit_ease,
            lap == 1,
        )

        clock = np.empty_like(crossing)
        np.put_along_axis(clock, order, crossing, axis=0)

        if box.any():
            nth = np.minimum(done, MAX_STOPS)
            visit = luck.pit_base * luck.pit_ratio[status, sims[0]] + luck.pit_delay[nth, row, sims]
            visit = np.maximum(visit, 1.0) + penalty + np.where(done == 0, first_delay, 0.0)
            visit = visit + _double_stack(clock, box, mates)
            clock = np.where(box, clock + visit, clock)
            penalty = np.where(box, 0.0, penalty)

        stopped = status == RED
        change = box | (stopped & ~out)
        if change.any():
            planned = np.take_along_axis(plan.stop_compound, done, axis=1)
            has_plan = due < laps
            compound = np.where(change & has_plan, planned, compound)
            first_stop = box & (done == 0)
            done = done + (change & has_plan)
            age = np.where(change, 0, age + 1)
            if first_stop.any():
                rank = clock.argsort(axis=0, kind="stable").argsort(axis=0, kind="stable") + 1
                rejoin = np.where(first_stop, rank, rejoin)
        else:
            age = age + 1

        if stopped.any():
            rank = clock.argsort(axis=0, kind="stable").argsort(axis=0, kind="stable")
            grid = clock.min(axis=0) + rank * RESTART_GAP_S
            clock = np.where(stopped & ~out, grid, clock)

        if plan.covers.any():
            cover = _cover_next_lap(order, gap, box) & plan.covers[:, None]

    clock = np.where(out, clock, clock + penalty)
    position = clock.argsort(axis=0, kind="stable").argsort(axis=0, kind="stable") + 1
    return SimulationResult(position, np.where(out, np.nan, clock), done, rejoin)


def _run_lap(
    start: F64,
    length: F64,
    gap: F64,
    clean: F64,
    boxing: NDArray[np.bool_],
    pass_luck: NDArray[np.float32],
    racing: NDArray[np.bool_],
    status: NDArray[np.int8],
    slow_sc: float,
    attack: F64,
    circuit_ease: float,
    opening: bool,
) -> F64:
    """Line crossing times, front to back. Everything is in running order at the lap's start.

    A car that catches the one ahead either passes, with the fitted probability, or queues
    behind it. While racing, a car on its way to the pits does not hold anybody up.
    """
    crossing = start + length
    if opening:
        # The start model already covers lap 1.
        return crossing
    behind_sc = status == SC
    spacing = np.where(behind_sc, QUEUE_GAP_S, RACING_GAP_S)
    frozen = ~racing
    # Time of the last and second-to-last car in the queue so far. The Safety Car leads it.
    floor = np.where(behind_sc, start[0] + slow_sc - QUEUE_GAP_S, -np.inf)
    back, second = floor.copy(), floor.copy()
    back_index = np.full(start.shape[1], -1)
    sims = np.arange(start.shape[1])
    advantage = np.clip(clean[:-1] - clean[1:], -3.0, 3.0)
    near = np.clip(1.0 - gap[1:] / ATTACK_RANGE_S, 0.0, 1.0)
    score = attack[0] + circuit_ease + attack[1] * advantage + attack[2] * near
    # Comparing log-odds avoids an exponential per car.
    luck = np.clip(pass_luck[1:], 1e-7, 1 - 1e-7)
    passes = np.log(luck / (1.0 - luck)) < score
    for k in range(start.shape[0]):
        mine = crossing[k]
        limit = back + spacing
        caught = mine < limit
        # Behind the Safety Car a car queues until the pit entry, like everybody else.
        staying = ~boxing[k] | behind_sc
        if k > 0 and (caught & staying).any():
            overtake = caught & passes[k - 1] & ~frozen & staying & (back_index >= 0)
            mine = np.where(caught & staying & ~overtake, limit, mine)
            if overtake.any():
                mine = np.where(overtake, np.maximum(mine, second + spacing), mine)
                losers = back_index[overtake]
                where = sims[overtake]
                pushed = np.maximum(crossing[losers, where], mine[overtake] + spacing[overtake])
                crossing[losers, where] = pushed
            crossing[k] = mine
        elif k == 0:
            overtake = np.zeros_like(staying)
            crossing[0] = mine = np.where(staying, np.maximum(mine, limit), mine)
        else:
            overtake = np.zeros_like(staying)
        # After a pass the overtaken car is last, and the passer is ahead of it.
        moved = staying & ~overtake
        second = np.where(moved, back, np.where(overtake, mine, second))
        if overtake.any():
            back = np.where(overtake, crossing[np.maximum(back_index, 0), sims], back)
        back = np.where(moved, mine, back)
        back_index = np.where(moved, k, back_index)
    return crossing


def _team_mates(setup: RaceSetup) -> list[tuple[int, int]]:
    by_team: dict[str, list[int]] = {}
    for i, car in enumerate(setup.cars):
        by_team.setdefault(car.team, []).append(i)
    return [(ids[0], ids[1]) for ids in by_team.values() if len(ids) == 2]


def _double_stack(clock: F64, box: NDArray[np.bool_], mates: Sequence[tuple[int, int]]) -> F64:
    """Wait of the second car when both cars of a team pit on the same lap."""
    wait = np.zeros_like(clock)
    for a, b in mates:
        both = box[a] & box[b]
        if both.any():
            lead = clock[b] - clock[a]
            queue = np.where(both, np.maximum(0.0, CREW_BUSY_S - np.abs(lead)), 0.0)
            wait[b] += np.where(lead >= 0, queue, 0.0)
            wait[a] += np.where(lead < 0, queue, 0.0)
    return wait


def _cover_next_lap(order: I64, gap: F64, box: NDArray[np.bool_]) -> NDArray[np.bool_]:
    """Cars whose close follower has just pitted, while they stayed out."""
    pitted = np.take_along_axis(box, order, axis=0)
    threatened = np.zeros_like(pitted)
    threatened[:-1] = pitted[1:] & (gap[1:] < COVER_GAP_S) & ~pitted[:-1]
    result = np.empty_like(threatened)
    np.put_along_axis(result, order, threatened, axis=0)
    return result
