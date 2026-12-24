"""All randomness of a race, drawn before any strategy is known.

Two strategies simulated with the same seed meet the same Safety Cars, the same tyres and the
same slow stops, so the difference between them comes from the strategies (common random numbers).
Blocks are seeded one by one: the first 1,000 simulations are the same however many follow.
"""

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from pitwall.data.schema import DRY_COMPOUNDS
from pitwall.sim.setup import RaceSetup
from pitwall.sim.strategy import MAX_STOPS

F32 = NDArray[np.float32]
F64 = NDArray[np.float64]
BLOCK = 1000
GREEN, VSC, SC, RED = 0, 1, 2, 3
KIND = {"vsc": VSC, "sc": SC, "red": RED}


@dataclass(frozen=True)
class Block:
    """Draws for BLOCK simulations (S) of D cars over N laps."""

    status: NDArray[np.int8]  # (N, S)
    noise: F32  # (N, D, S)
    pass_luck: F32  # (N, D, S), uniform
    pace: F64  # (D, S)
    start_gap: F64  # (D, S)
    retire_lap: NDArray[np.int64]  # (D, S), beyond the race if never
    trend: F64  # (S,)
    dirty_air: F64  # (S,)
    tyre: F64  # (3, max age + 1, S): offset plus wear
    pit_base: F64  # (S,)
    pit_ratio: F64  # (4, S), by status
    pit_delay: F64  # (stops, D, S)


def draw_block(setup: RaceSetup, seed: int, index: int) -> Block:
    rng = np.random.default_rng(np.random.SeedSequence([seed, index]))
    models, laps, cars, size = setup.models, setup.laps, len(setup.cars), BLOCK
    status = _statuses(setup, rng, size)
    noise = rng.standard_normal((laps, cars, size), dtype=np.float32)
    noise *= np.float32(models.laptime.noise_sd)
    pass_luck = rng.random((laps, cars, size), dtype=np.float32)

    usual = np.array([c.pace for c in setup.cars])[:, None]
    pace = usual + rng.normal(0.0, models.pace.residual_sd, size=(cars, size))
    slots = np.array([c.grid for c in setup.cars], dtype=float)[:, None] - 1.0
    start_gap = slots * models.start.per_slot + rng.normal(0.0, models.start.sd, size=(cars, size))
    retire = rng.geometric(models.retirement_rate, size=(cars, size))

    draws = models.laptime.draws(
        setup.circuit, setup.season, size, rng, practice_wear=setup.practice_wear
    )
    # A set can be older than the race is long if it was used before.
    oldest = laps + 40
    tyre = np.stack(
        [
            (draws.get(f"offset_{c}")[:, None] + setup.wear_factor * draws.wear(c, oldest)).T
            for c in DRY_COMPOUNDS
        ]
    )
    ratio = np.ones((4, size))
    for name, code in (("vsc", VSC), ("sc", SC)):
        typical, _ = models.pitloss.ratio.get(name, (1.0, 0.0))
        ratio[code] = typical
    ratio[RED] = 0.0
    delay = models.pitloss.sample_delay((MAX_STOPS + 1, cars, size), rng)
    delay += rng.normal(0.0, models.pitloss.stop_sd, size=delay.shape)
    if setup.unsafe_release_risk > 0:
        delay += 5.0 * (rng.random(delay.shape) < setup.unsafe_release_risk)
    return Block(
        status=status,
        noise=noise,
        pass_luck=pass_luck,
        pace=pace,
        start_gap=start_gap,
        retire_lap=retire,
        trend=draws.get("trend"),
        dirty_air=np.maximum(0.0, draws.get("dirty_air")),
        tyre=tyre,
        pit_base=models.pitloss.sample_race_base(setup.circuit, size, rng),
        pit_ratio=ratio,
        pit_delay=delay,
    )


def _statuses(setup: RaceSetup, rng: np.random.Generator, size: int) -> NDArray[np.int8]:
    laps, model = setup.laps, setup.models.neutralisation
    status = np.zeros((laps, size), dtype=np.int8)
    # Drawn even when switched off, so the switch does not change any other draw.
    chance = rng.random((3, laps, size))
    lengths = {
        kind: model.sample_duration(kind, laps * size, rng).reshape(laps, size) for kind in KIND
    }
    if setup.random_neutralisations:
        hazards = {k: model.hazard(k, setup.circuit, laps) for k in KIND}
        busy_until = np.zeros(size, dtype=np.int64)
        for lap in range(laps):
            for row, (kind, code) in enumerate(KIND.items()):
                begins = (chance[row, lap] < hazards[kind][lap]) & (busy_until <= lap)
                if not begins.any():
                    continue
                # A red flag stops the race on one lap. What follows is a restart.
                length = np.ones(size, dtype=np.int64) if code == RED else lengths[kind][lap]
                for ahead in range(int(length[begins].max())):
                    if lap + ahead < laps:
                        status[lap + ahead, begins & (length > ahead)] = code
                busy_until = np.where(begins, lap + length, busy_until)
    # A separate stream, so that adding an event leaves every other draw as it was.
    unknown = rng.spawn(1)[0]
    for event in setup.events:
        first = event.start_lap - 1
        if event.kind == "red":
            lasts = np.ones(size, dtype=np.int64)
        elif event.laps is not None:
            lasts = np.full(size, event.laps, dtype=np.int64)
        else:
            seen = model.durations[event.kind]
            longer = seen[seen > event.elapsed]
            left = longer - event.elapsed if len(longer) else np.array([1])
            lasts = np.asarray(unknown.choice(left, size=size), dtype=np.int64)
        since = np.arange(laps - first)[:, None]
        status[first:][since < lasts] = KIND[event.kind]
    return status
