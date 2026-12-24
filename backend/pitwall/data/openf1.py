"""OpenF1 adapter. See docs/SOURCES.md for terms, limits and known faults."""

from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import structlog

from pitwall.config import circuits
from pitwall.data.errors import RaceNotFoundError
from pitwall.data.http import ApiClient, RateLimiter, RawCache
from pitwall.data.normalize import Row, normalize
from pitwall.data.practice import long_runs
from pitwall.data.schema import RaceRef, RaceTables

log = structlog.get_logger(__name__)
BASE_URL = "https://api.openf1.org/v1"
FIRST_SEASON = 2023
# Published limits are 3/s and 30/min. Staying below them avoids 429s from timing jitter.
LIMITS = [(2, 1.0), (28, 60.0)]
RACE_TABLES = ("drivers", "laps", "stints", "pit", "race_control", "weather", "session_result")
MAY_BE_EMPTY = frozenset({"pit", "starting_grid"})
# Races per request. Laps are about half a megabyte per race.
BATCH = {"laps": 8}
DEFAULT_BATCH = 24
SESSIONS_MAX_AGE_S = 24 * 3600.0
LIVE_MARGIN = timedelta(minutes=30)


class OpenF1Provider:
    name = "openf1"

    def __init__(
        self,
        cache_dir: Path,
        *,
        limiter: RateLimiter | None = None,
        transport: httpx.BaseTransport | None = None,
        now: datetime | None = None,
    ) -> None:
        self._cache = RawCache(cache_dir / "openf1")
        self._client = ApiClient(
            "OpenF1", BASE_URL, limiter or RateLimiter(LIMITS), transport=transport
        )
        self._now = now

    def _current_time(self) -> datetime:
        return self._now or datetime.now(UTC)

    def _season_table(self, table: str, season: int) -> list[Row]:
        key = f"{table}/{season}"
        max_age = SESSIONS_MAX_AGE_S if season >= self._current_time().year else None
        cached = self._cache.get(key, max_age)
        if cached is None:
            cached = self._client.get_json(f"/{table}", [("year", str(season))]) or []
            if cached:
                self._cache.put(key, cached)
        return list(cached)

    def list_races(self, season: int) -> list[RaceRef]:
        if season < FIRST_SEASON:
            raise RaceNotFoundError(
                f"OpenF1 has no data for {season}.", f"Choose a season from {FIRST_SEASON} on."
            )
        by_meeting: dict[int, dict[str, Row]] = defaultdict(dict)
        for session in self._season_table("sessions", season):
            if not session.get("is_cancelled"):
                by_meeting[session["meeting_key"]][session["session_name"]] = session
        names = {
            m["meeting_key"]: m["meeting_name"] for m in self._season_table("meetings", season)
        }
        slugs = {c.openf1_key: c.slug for c in circuits().values()}
        refs = []
        meetings = [m for m in by_meeting.items() if "Race" in m[1]]
        meetings.sort(key=lambda item: item[1]["Race"]["date_start"])
        for number, (meeting_key, sessions) in enumerate(meetings, start=1):
            race = sessions["Race"]
            slug = slugs.get(race["circuit_key"])
            if slug is None:
                log.warning("unknown circuit skipped", circuit=race["circuit_short_name"])
                continue
            keys = {"race": str(race["session_key"])}
            if "Qualifying" in sessions:
                keys["qualifying"] = str(sessions["Qualifying"]["session_key"])
            for name, session in sessions.items():
                # Only what was over before the race started may inform a prediction.
                if name.startswith("Practice") and session["date_end"] < race["date_start"]:
                    keys[name] = f"{session['session_key']} {session['date_end']}"
            refs.append(
                RaceRef(
                    race_id=f"{season}-{slug}",
                    season=season,
                    circuit=slug,
                    name=names.get(meeting_key) or str(race["circuit_short_name"]),
                    country=race["country_name"],
                    start_time=datetime.fromisoformat(race["date_start"]),
                    end_time=datetime.fromisoformat(race["date_end"]),
                    round=number,
                    is_sprint_weekend="Sprint" in sessions,
                    keys=keys,
                )
            )
        return refs

    def prefetch(self, refs: Sequence[RaceRef]) -> None:
        """Download several races with few requests. Already cached tables are skipped."""
        ready = [ref for ref in refs if self._is_finished(ref)]
        for table in RACE_TABLES:
            self._fetch(table, [ref.keys["race"] for ref in ready])
        self._fetch(
            "starting_grid", [r.keys["qualifying"] for r in ready if "qualifying" in r.keys]
        )
        self._fetch_practice(ready)

    def _fetch_practice(self, refs: Sequence[RaceRef]) -> None:
        keys = [key for r in refs for _, key, _ in _practice_sessions(r)]
        for table in ("laps", "stints"):
            self._fetch(table, keys, may_be_empty=True)

    def _is_finished(self, ref: RaceRef) -> bool:
        return self._current_time() > ref.end_time + LIVE_MARGIN

    def _fetch(
        self, table: str, session_keys: Sequence[str], *, may_be_empty: bool = False
    ) -> None:
        wanted = [k for k in session_keys if not self._cache.has(f"{table}/{k}")]
        size = BATCH.get(table, DEFAULT_BATCH)
        for start in range(0, len(wanted), size):
            batch = wanted[start : start + size]
            rows = self._client.get_json(f"/{table}", [("session_key", k) for k in batch]) or []
            grouped: dict[str, list[Row]] = {k: [] for k in batch}
            for row in rows:
                grouped[str(row["session_key"])].append(row)
            for key, group in grouped.items():
                # An empty answer for a table every race has may be a passing fault.
                if group or may_be_empty or table in MAY_BE_EMPTY:
                    self._cache.put(f"{table}/{key}", group)
            log.info("fetched", source="openf1", table=table, races=len(batch), rows=len(rows))

    def positions(
        self, ref: RaceRef, driver_number: int, lap: int, start: datetime, end: datetime
    ) -> list[Row]:
        """Where one car was during a short window, normally one lap. Kept in the raw cache."""
        key = f"location/{ref.keys['race']}-{driver_number}-{lap}"
        cached = self._cache.get(key)
        if cached is None:
            window = [
                ("session_key", ref.keys["race"]),
                ("driver_number", str(driver_number)),
                ("date>", start.isoformat()),
                ("date<", end.isoformat()),
            ]
            cached = self._client.get_json("/location", window) or []
            if cached:
                self._cache.put(key, cached)
        return list(cached)

    def load(self, ref: RaceRef) -> RaceTables:
        if not self._is_finished(ref):
            raise RaceNotFoundError(
                f"{ref.name} {ref.season} has not finished.",
                "Free data appears about 30 minutes after a race ends.",
            )
        self.prefetch([ref])
        raw = {t: self._cache.get(f"{t}/{ref.keys['race']}") or [] for t in RACE_TABLES}
        for table in ("drivers", "laps", "session_result"):
            if not raw[table]:
                raise RaceNotFoundError(
                    f"OpenF1 returned no {table} for {ref.name} {ref.season}.",
                    "Try again later, or choose another race.",
                )
        qualifying = ref.keys.get("qualifying")
        grid = (self._cache.get(f"starting_grid/{qualifying}") if qualifying else None) or []
        base = {"race_id": ref.race_id, "source": "openf1"}
        practice = [
            run
            for name, key, ended in _practice_sessions(ref)
            for run in long_runs(
                base,
                name,
                ended,
                self._cache.get(f"laps/{key}") or [],
                self._cache.get(f"stints/{key}") or [],
            )
        ]
        return normalize("openf1", ref, raw, grid, practice)


def _practice_sessions(ref: RaceRef) -> list[tuple[str, str, datetime]]:
    """Name, session key and end of each practice session of the weekend."""
    found = []
    for name, value in ref.keys.items():
        if name.startswith("Practice"):
            key, _, ended = value.partition(" ")
            found.append((name, key, datetime.fromisoformat(ended)))
    return found
