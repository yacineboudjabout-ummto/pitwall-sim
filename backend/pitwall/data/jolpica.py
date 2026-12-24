"""Jolpica-F1 adapter (Ergast-compatible). It has no tyre compounds and no track status."""

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

from pitwall.config import circuits
from pitwall.data.errors import RaceNotFoundError
from pitwall.data.http import ApiClient, RateLimiter, RawCache
from pitwall.data.schema import RaceRef, RaceTables

BASE_URL = "https://api.jolpi.ca/ergast/f1"
# Published limits are 4/s and 500/h, and are expected to shrink. Bursts of 3/s already drew
# HTTP 429 on 2026-12-24, so requests are spread out instead.
LIMITS = [(1, 0.5), (450, 3600.0)]
PAGE = 100
SCHEDULE_MAX_AGE_S = 24 * 3600.0
RACE_LENGTH = timedelta(hours=3)
# positionText letters: https://github.com/jolpica/jolpica-f1/blob/main/docs/endpoints/results.md
STATUS_BY_LETTER = {"D": "dsq", "E": "dsq", "W": "dns", "F": "dns", "N": "unclassified", "R": "dnf"}

Row = dict[str, Any]


def parse_duration(text: str | None) -> float | None:
    """Seconds from "24.941", "1:31.142" or "1:26:33.291"."""
    if not text:
        return None
    seconds = 0.0
    for part in text.split(":"):
        seconds = seconds * 60 + float(part)
    return seconds


class JolpicaProvider:
    name = "jolpica"

    def __init__(
        self,
        cache_dir: Path,
        *,
        limiter: RateLimiter | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._cache = RawCache(cache_dir / "jolpica")
        self._client = ApiClient(
            "Jolpica", BASE_URL, limiter or RateLimiter(LIMITS), transport=transport
        )

    def _races(self, path: str, inner: str | None, max_age_s: float | None = None) -> list[Row]:
        """Every page of a race table. With `inner`, rows of that list are joined per race."""
        cached = self._cache.get(path, max_age_s)
        if cached is not None:
            return list(cached)
        races: list[Row] = []
        offset, total = 0, 1
        while offset < total:
            params = [("limit", str(PAGE)), ("offset", str(offset))]
            body = self._client.get_json(f"/{path}.json", params)
            if body is None:
                break
            data = body["MRData"]
            total = int(data["total"])
            # The server may cap the page size, so trust the size it reports.
            offset += int(data["limit"])
            for race in data["RaceTable"]["Races"]:
                if inner is not None and races:
                    races[0][inner] += race[inner]
                else:
                    races.append(race)
        if races:
            self._cache.put(path, races)
        return races

    def list_races(self, season: int) -> list[RaceRef]:
        slugs = {c.jolpica_id: c.slug for c in circuits().values()}
        refs: list[RaceRef] = []
        seen: dict[str, int] = defaultdict(int)
        for race in self._races(f"{season}/races", None, SCHEDULE_MAX_AGE_S):
            circuit_id = race["Circuit"]["circuitId"]
            slug = slugs.get(circuit_id, circuit_id.replace("_", "-"))
            seen[slug] += 1
            suffix = f"-{seen[slug]}" if seen[slug] > 1 else ""
            clock = race.get("time", "12:00:00Z").replace("Z", "+00:00")
            start = datetime.fromisoformat(f"{race['date']}T{clock}")
            refs.append(
                RaceRef(
                    race_id=f"{season}-{slug}{suffix}",
                    season=season,
                    circuit=slug,
                    name=race["raceName"],
                    country=race["Circuit"]["Location"]["country"],
                    start_time=start,
                    end_time=start + RACE_LENGTH,
                    round=int(race["round"]),
                    is_sprint_weekend="Sprint" in race,
                    keys={"round": race["round"]},
                )
            )
        return refs

    def load(self, ref: RaceRef) -> RaceTables:
        if datetime.now(UTC) < ref.end_time:
            raise RaceNotFoundError(f"{ref.name} {ref.season} has not finished.", "Try later.")
        prefix = f"{ref.season}/{ref.keys['round']}"
        results = self._races(f"{prefix}/results", "Results")
        if not results:
            raise RaceNotFoundError(
                f"Jolpica has no results for {ref.name} {ref.season}.", "Choose another race."
            )
        laps = self._races(f"{prefix}/laps", "Laps")
        stops = self._races(f"{prefix}/pitstops", "PitStops")
        return _normalize(
            ref,
            results[0]["Results"],
            laps[0]["Laps"] if laps else [],
            stops[0]["PitStops"] if stops else [],
        )


def _normalize(
    ref: RaceRef, raw_results: list[Row], raw_laps: list[Row], raw_stops: list[Row]
) -> RaceTables:
    base = {"race_id": ref.race_id, "source": "jolpica"}
    numbers = {r["Driver"]["driverId"]: int(r["number"]) for r in raw_results}
    results: list[Row] = []
    drivers: list[Row] = []
    for r in raw_results:
        text = r["positionText"]
        results.append(
            {
                **base,
                "driver_number": int(r["number"]),
                "position": int(text) if text.isdigit() else None,
                # Grid 0 means a pit-lane start.
                "grid": int(r["grid"]) or None,
                "laps": int(r["laps"]),
                "status": "finished" if text.isdigit() else STATUS_BY_LETTER[text],
                "race_time_s": int(r["Time"]["millis"]) / 1000 if "Time" in r else None,
                "points": float(r["points"]),
            }
        )
        driver = r["Driver"]
        drivers.append(
            {
                **base,
                "driver_number": int(r["number"]),
                "code": driver.get("code", driver["familyName"][:3].upper()),
                "full_name": f"{driver['givenName']} {driver['familyName']}",
                "team": r["Constructor"]["name"],
                "team_colour": None,
            }
        )
    stops: list[Row] = [
        {
            **base,
            "driver_number": numbers[s["driverId"]],
            "lap": int(s["lap"]),
            "kind": "stop",
            "lane_time_s": parse_duration(s.get("duration")),
            "stationary_time_s": None,
            "track_status": "green",
            "time": None,
        }
        for s in raw_stops
    ]
    in_laps = {(s["driver_number"], s["lap"]) for s in stops}
    laps = [
        {
            **base,
            "driver_number": numbers[t["driverId"]],
            "lap": int(lap["number"]),
            "lap_time_s": parse_duration(t["time"]),
            "position": int(t["position"]),
            "is_in_lap": (numbers[t["driverId"]], int(lap["number"])) in in_laps,
            "is_out_lap": (numbers[t["driverId"]], int(lap["number"]) - 1) in in_laps,
            "track_status": "green",
        }
        for lap in raw_laps
        for t in lap["Timings"]
    ]
    stints = []
    for r in results:
        number, start, stint = r["driver_number"], 1, 1
        ends = sorted(lap for n, lap in in_laps if n == number and lap < r["laps"])
        for end in [*ends, r["laps"]] if r["laps"] else []:
            stints.append(
                {
                    **base,
                    "driver_number": number,
                    "stint": stint,
                    "lap_start": start,
                    "lap_end": end,
                    "compound": "UNKNOWN",
                    "tyre_age_at_start": 0,
                }
            )
            start, stint = end + 1, stint + 1
    race = {
        **base,
        "season": ref.season,
        "round": ref.round,
        "name": ref.name,
        "circuit": ref.circuit,
        "country": ref.country,
        "start_time": ref.start_time,
        "laps_completed": max(r["laps"] for r in results),
        "is_sprint_weekend": ref.is_sprint_weekend,
        "is_synthetic": False,
    }
    return RaceTables.build(
        {
            "races": [race],
            "drivers": drivers,
            "laps": laps,
            "stints": stints,
            "pit_stops": stops,
            "results": results,
        },
        notes=("Jolpica has no tyre compounds, tyre ages or track status",),
    )
