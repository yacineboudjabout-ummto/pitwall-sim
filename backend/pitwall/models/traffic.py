"""Overtaking: how likely a car passes the one ahead within a lap."""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from pitwall.data.schema import RaceTables
from pitwall.models.clean import annotate
from pitwall.models.laptime import LapTimeModel

Array = NDArray[np.float64]
ATTACK_RANGE_S = 2.0
FEATURES = ("intercept", "pace_advantage_s", "closeness")
EM_STEPS = 30


@dataclass(frozen=True)
class OvertakeModel:
    coefficients: Array
    covariance: Array
    # Log-odds difference per circuit. Negative means passing is harder than average.
    circuits: dict[str, float]
    circuit_sd: float
    attempts: int
    passes: int

    def probability(self, pace_advantage_s: Array, gap_s: Array, circuit: str) -> Array:
        """Chance of a pass this lap. Zero when the car ahead is out of range."""
        near = np.clip(1.0 - gap_s / ATTACK_RANGE_S, 0.0, 1.0)
        b = self.coefficients
        score = b[0] + b[1] * pace_advantage_s + b[2] * near + self.circuits.get(circuit, 0.0)
        return np.asarray(np.where(gap_s < ATTACK_RANGE_S, _sigmoid(score), 0.0))


def _sigmoid(x: Array) -> Array:
    return np.asarray(1.0 / (1.0 + np.exp(-np.clip(x, -30.0, 30.0))))


def duels(race: RaceTables, model: LapTimeModel) -> pd.DataFrame:
    """Every green lap that starts with a car within range of the one ahead on the same lap."""
    laps = annotate(race)
    laps["expected"] = model.expected(laps)
    laps["previous"] = laps.groupby("driver_number")["position"].shift()
    calm = (
        (laps["track_status"] == "green")
        & ~laps["is_in_lap"].astype(bool)
        & ~laps["is_out_lap"].astype(bool)
        & (laps["lap"] > 2)
        & laps[["start_time", "position", "previous", "expected"]].notna().all(axis=1)
    )
    usable = laps.loc[
        calm, ["driver_number", "lap", "start_time", "position", "previous", "expected"]
    ].astype({"previous": "int64", "position": "int64"})
    chasing = usable.assign(target=usable["previous"] - 1)
    pairs = chasing.merge(
        usable, left_on=["lap", "target"], right_on=["lap", "previous"], suffixes=("", "_ahead")
    )
    pairs["gap_s"] = (pairs["start_time"] - pairs["start_time_ahead"]).dt.total_seconds()
    pairs = pairs[(pairs["gap_s"] > 0) & (pairs["gap_s"] < ATTACK_RANGE_S)]
    return pd.DataFrame(
        {
            "race_id": race.race_id,
            "circuit": str(race.races["circuit"].iloc[0]),
            "pace_advantage_s": pairs["expected_ahead"] - pairs["expected"],
            "gap_s": pairs["gap_s"],
            "passed": pairs["position"] < pairs["position_ahead"],
        }
    ).reset_index(drop=True)


def fit_overtaking(frames: Sequence[pd.DataFrame]) -> OvertakeModel:
    """Logistic regression with a shrunk effect per circuit (Laplace approximation)."""
    data = pd.concat([f for f in frames if len(f)], ignore_index=True)
    names = sorted(data["circuit"].unique())
    y = data["passed"].to_numpy(dtype=float)
    if not 0 < y.sum() < len(y):
        raise ValueError("Overtaking needs both passes and failed attempts.")
    # Pace differences beyond 3 s a lap mean damage or a problem, not a duel.
    advantage = np.clip(data["pace_advantage_s"].to_numpy(dtype=float), -3.0, 3.0)
    near = 1.0 - data["gap_s"].to_numpy(dtype=float) / ATTACK_RANGE_S
    fixed = np.column_stack([np.ones(len(data)), advantage, near])
    dummies = (data["circuit"].to_numpy()[:, None] == np.array(names)[None, :]).astype(float)
    x = np.hstack([fixed, dummies])
    k = fixed.shape[1]
    beta = np.zeros(x.shape[1])
    beta[0] = np.log(y.mean() / (1.0 - y.mean()))
    variance = 0.25
    covariance = np.eye(len(beta))
    for _ in range(EM_STEPS):
        penalty = np.concatenate([np.full(k, 1.0 / 25.0), np.full(len(names), 1.0 / variance)])
        for _ in range(25):
            p = _sigmoid(x @ beta)
            gradient = x.T @ (y - p) - penalty * beta
            hessian = (x * (p * (1.0 - p))[:, None]).T @ x + np.diag(penalty)
            step = np.linalg.solve(hessian, gradient)
            beta = beta + step
            if np.abs(step).max() < 1e-8:
                break
        covariance = np.linalg.inv(hessian)
        updated = float(np.mean(beta[k:] ** 2 + np.diag(covariance)[k:]))
        if abs(updated - variance) < 1e-5:
            break
        variance = max(updated, 1e-3)
    return OvertakeModel(
        coefficients=beta[:k],
        covariance=covariance[:k, :k],
        circuits=dict(zip(names, beta[k:].tolist(), strict=True)),
        circuit_sd=float(np.sqrt(variance)),
        attempts=len(y),
        passes=int(y.sum()),
    )
