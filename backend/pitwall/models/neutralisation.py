"""How often, when and for how long a race is neutralised."""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from scipy.special import gammaln

from pitwall.data.schema import RaceTables

Array = NDArray[np.float64]
KINDS = ("sc", "vsc", "red")
PHASES = ("first_lap", "early", "middle", "late")
# Prior strength of circuit differences, tried on this grid. Large means circuits are alike.
STRENGTHS = np.array([0.5, 1, 2, 3, 5, 8, 12, 20, 40, 100.0])
PRIOR_EVENTS = 0.5
# Weight of the overall rate against each phase's own data, in races.
PRIOR_RACES = 2.0


def phase_of(lap: Array, race_laps: int) -> NDArray[np.int64]:
    """0 for lap 1, then 1 to 3 for the thirds of the race."""
    thirds = np.minimum((lap - 1) * 3 // race_laps, 2).astype(np.int64) + 1
    return np.where(lap <= 1, 0, thirds)


@dataclass(frozen=True)
class NeutralisationModel:
    # Events per lap, by kind and phase.
    rates: dict[str, Array]
    # Multiplier per circuit, by kind. 1 means an average circuit.
    multipliers: dict[str, dict[str, float]]
    strengths: dict[str, float]
    # Observed lengths in laps, resampled by the simulator.
    durations: dict[str, NDArray[np.int64]]
    # Lap time relative to the driver's green-flag median.
    pace: dict[str, float]
    races: int

    def hazard(self, kind: str, circuit: str, race_laps: int) -> Array:
        """Chance that a neutralisation of this kind starts on each lap."""
        laps = np.arange(1, race_laps + 1, dtype=float)
        rate = self.rates[kind][phase_of(laps, race_laps)]
        return np.asarray(1.0 - np.exp(-rate * self.multipliers[kind].get(circuit, 1.0)))

    def probability(self, kind: str, circuit: str, race_laps: int) -> float:
        """Chance of at least one in the race."""
        return float(1.0 - np.prod(1.0 - self.hazard(kind, circuit, race_laps)))

    def sample_duration(self, kind: str, size: int, rng: np.random.Generator) -> NDArray[np.int64]:
        return np.asarray(rng.choice(self.durations[kind], size=size))


def _strength(events: Array, expected: Array) -> float:
    """Strength of the gamma prior on circuit multipliers with the best marginal likelihood."""
    scores = [
        float(
            np.sum(
                gammaln(a + events)
                - gammaln(a)
                + a * np.log(a / (a + expected))
                + events * np.log(expected / (a + expected))
            )
        )
        for a in STRENGTHS
    ]
    return float(STRENGTHS[int(np.argmax(scores))])


def fit_neutralisation(races: Sequence[RaceTables]) -> NeutralisationModel:
    if not races:
        raise ValueError("No races to learn neutralisations from.")
    exposure = np.zeros(len(PHASES))
    counts = {k: np.zeros(len(PHASES)) for k in KINDS}
    durations: dict[str, list[int]] = {k: [] for k in KINDS}
    seen: dict[str, dict[str, float]] = {k: {} for k in KINDS}
    laps_by_circuit: dict[str, Array] = {}
    ratios: dict[str, list[float]] = {"sc": [], "vsc": []}
    for race in races:
        info = race.races.iloc[0]
        circuit, length = str(info["circuit"]), int(info["laps_completed"])
        per_phase = np.bincount(
            phase_of(np.arange(1, length + 1, dtype=float), length), minlength=len(PHASES)
        ).astype(float)
        exposure += per_phase
        laps_by_circuit[circuit] = laps_by_circuit.get(circuit, np.zeros(len(PHASES))) + per_phase
        for period in race.track_status.to_dict("records"):
            kind = period["status"]
            if kind not in KINDS:
                continue
            start = min(int(period["lap_start"]), length)
            counts[kind][phase_of(np.array([float(start)]), length)[0]] += 1
            durations[kind].append(int(period["lap_end"]) - int(period["lap_start"]) + 1)
            seen[kind][circuit] = seen[kind].get(circuit, 0.0) + 1
        laps = race.laps[
            ~race.laps["is_in_lap"] & ~race.laps["is_out_lap"] & (race.laps["lap"] > 1)
        ]
        green = (
            laps[laps["track_status"] == "green"].groupby("driver_number")["lap_time_s"].median()
        )
        relative = laps["lap_time_s"] / laps["driver_number"].map(green)
        for kind in ratios:
            ratios[kind] += relative[laps["track_status"] == kind].dropna().tolist()

    average = exposure / len(races)
    rates, multipliers, strengths = {}, {}, {}
    for kind in KINDS:
        # Each phase starts from the overall rate, so an unlucky phase never gets a rate of zero.
        overall = max(counts[kind].sum(), PRIOR_EVENTS) / exposure.sum()
        prior_laps = PRIOR_RACES * average
        rates[kind] = (counts[kind] + overall * prior_laps) / (exposure + prior_laps)
        names = sorted(laps_by_circuit)
        events = np.array([seen[kind].get(c, 0.0) for c in names])
        expected = np.array([float(laps_by_circuit[c] @ rates[kind]) for c in names])
        strengths[kind] = _strength(events, expected)
        posterior = (strengths[kind] + events) / (strengths[kind] + expected)
        multipliers[kind] = dict(zip(names, posterior.tolist(), strict=True))
    usual = {"sc": 4, "vsc": 2, "red": 1}
    return NeutralisationModel(
        rates=rates,
        multipliers=multipliers,
        strengths=strengths,
        durations={k: np.array(durations[k] or [usual[k]], dtype=np.int64) for k in KINDS},
        pace={k: float(np.median(v)) if v else 1.0 for k, v in ratios.items()},
        races=len(races),
    )
