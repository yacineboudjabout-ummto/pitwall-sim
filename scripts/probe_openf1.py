"""Measure what OpenF1 holds for every race since 2023.

Regenerates the coverage figures quoted in docs/SOURCES.md. Standard library
only. Responses are cached in the output folder; delete it for a fresh run.

    python3 scripts/probe_openf1.py .probe
"""

import json
import re
import statistics
import sys
import time
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BASE = "https://api.openf1.org/v1"
SEASONS = (2023, 2024, 2025, 2026)
SPACING_S = 2.1  # free tier: 30 requests per minute
LAPS_BATCH = 8  # races per laps request, about 4 MB
# "CHEQUERED FLAG" contains "RED FLAG", hence the lookbehind.
RED_FLAG = re.compile(r"(?<!CHEQUE)RED FLAG")


def fetch(out: Path, name: str, query: str) -> list[dict]:
    path = out / f"{name}.json"
    if path.exists():
        return json.loads(path.read_text())
    request = urllib.request.Request(
        f"{BASE}/{query}", headers={"User-Agent": "pitwall-sim-probe/0.1"}
    )
    for attempt in range(5):
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                body = response.read()
        except urllib.error.HTTPError as error:
            if error.code != 429:
                raise
            time.sleep(8 * (attempt + 1))
            continue
        path.write_bytes(body)
        return json.loads(body)
    raise RuntimeError(f"still rate limited after 5 attempts: {name}")


def collect(out: Path) -> tuple[dict[int, dict], dict[str, list[dict]]]:
    races: dict[int, dict] = {}
    for year in SEASONS:
        for s in fetch(out, f"sessions_{year}", f"sessions?year={year}&session_name=Race"):
            if not s["is_cancelled"]:
                races[s["session_key"]] = s
        time.sleep(SPACING_S)
    jobs = []
    for year in SEASONS:
        keys = [k for k, s in races.items() if s["year"] == year]
        for table in ("stints", "pit", "race_control", "session_result"):
            jobs.append((table, year, 0, keys))
        for i in range(0, len(keys), LAPS_BATCH):
            jobs.append(("laps", year, i, keys[i : i + LAPS_BATCH]))
    tables: dict[str, list[dict]] = defaultdict(list)
    with ThreadPoolExecutor(3) as pool:
        futures = []
        for table, year, i, keys in jobs:
            name = f"{table}_{year}_{i}"
            query = f"{table}?" + "&".join(f"session_key={k}" for k in keys)
            cached = (out / f"{name}.json").exists()
            futures.append((table, pool.submit(fetch, out, name, query)))
            if not cached:
                time.sleep(SPACING_S)
        for table, future in futures:
            tables[table].extend(future.result())
    return races, tables


def report(races: dict[int, dict], tables: dict[str, list[dict]]) -> None:
    def label(key: int) -> str:
        return f"{races[key]['year']} {races[key]['circuit_short_name']}"

    def year(row: dict) -> int:
        return races[row["session_key"]]["year"]

    laps, stints, pit = tables["laps"], tables["stints"], tables["pit"]
    control, results = tables["race_control"], tables["session_result"]

    print("completed races:", dict(Counter(s["year"] for s in races.values())))
    print("lap rows:", dict(sorted(Counter(map(year, laps)).items())))

    have, official = Counter(r["session_key"] for r in laps), Counter()
    for r in results:
        official[r["session_key"]] += r["number_of_laps"] or 0
    print(
        "races with under 98% of official laps:",
        {label(k): f"{have[k]}/{n}" for k, n in official.items() if have[k] < 0.98 * n},
    )

    with_pit = {r["session_key"] for r in pit}
    print("races with no pit rows:", [label(k) for k in races if k not in with_pit])
    print(
        "pit rows with stationary time:",
        dict(sorted(Counter(year(r) for r in pit if r["stop_duration"]).items())),
    )
    first = min(
        (races[r["session_key"]]["date_start"], label(r["session_key"]))
        for r in pit
        if r["stop_duration"]
    )
    print("first race with stationary time:", first[1])
    still = [r["stop_duration"] for r in pit if r["stop_duration"]]
    q = statistics.quantiles(still, n=20)
    print(f"stationary seconds: n={len(still)} p5={q[0]:.1f} p50={q[9]:.1f} p95={q[18]:.1f}")

    changes = {
        (s["session_key"], s["driver_number"], s["lap_start"] + d)
        for s in stints
        if s["stint_number"] > 1
        for d in (-1, 0)
    }
    other = sum((r["session_key"], r["driver_number"], r["lap_number"]) not in changes for r in pit)
    print(f"pit rows without a new stint: {other} of {len(pit)}")
    lane = [r["lane_duration"] for r in pit if r["lane_duration"]]
    print(f"lane times over 600 s: {sum(x > 600 for x in lane)} of {len(lane)}")
    print("stints ending before they start:", sum(s["lap_end"] < s["lap_start"] for s in stints))
    print(
        "stints with unknown compound:",
        sum(s["compound"] in (None, "UNKNOWN", "TEST_UNKNOWN") for s in stints),
    )

    wet = {s["session_key"] for s in stints if s["compound"] in ("INTERMEDIATE", "WET")}
    print("races with wet-weather tyres:", [label(k) for k in races if k in wet])
    red = {
        r["session_key"]
        for r in control
        if RED_FLAG.search(r["message"] or "") and "INFRINGEMENT" not in r["message"]
    }
    print("races with a red flag:", [label(k) for k in races if k in red])
    sc, vsc = Counter(), Counter()
    for r in control:
        if r["category"] == "SafetyCar" and "DEPLOYED" in r["message"]:
            (vsc if "VIRTUAL" in r["message"] or "VSC" in r["message"] else sc)[year(r)] += 1
    print("SC deployments:", dict(sorted(sc.items())), "VSC:", dict(sorted(vsc.items())))


if __name__ == "__main__":
    folder = Path(sys.argv[1] if len(sys.argv) > 1 else ".probe")
    folder.mkdir(parents=True, exist_ok=True)
    report(*collect(folder))
