"""The API over the synthetic demo race."""

import json
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from pitwall.api.app import create_app
from pitwall.data.demo import DEMO_RACE_ID, build_demo
from pitwall.data.store import RaceStore

RACE = f"/api/v1/races/{DEMO_RACE_ID}"
PLAN = {"start": "MEDIUM", "stops": [{"lap": 25, "compound": "HARD"}]}


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    root = tmp_path_factory.mktemp("data")
    build_demo(RaceStore(root))
    with TestClient(create_app(root), raise_server_exceptions=False) as found:
        assert (
            found.post(f"{RACE}/simulate", json={"driver": "S01", "strategy": PLAN}).status_code
            == 409
        )
        finish(found, found.post(f"{RACE}/prepare").json())
        yield found


def finish(client: TestClient, job: dict[str, Any]) -> dict[str, Any]:
    for _ in range(600):
        now = client.get(f"/api/v1/jobs/{job['job_id']}").json()
        if now["state"] in ("done", "failed"):
            assert now["state"] == "done", now
            return now
        time.sleep(0.1)
    raise AssertionError("job did not finish")


def result(client: TestClient, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    started = client.post(path, json=body)
    assert started.status_code == 202, started.text
    job = finish(client, started.json())
    return client.get(f"/api/v1/jobs/{job['job_id']}/result").json()


def test_lists_only_the_demo_race_and_marks_it(client: TestClient) -> None:
    [race] = client.get("/api/v1/races").json()
    assert race["is_synthetic"]
    assert "synthetic" in race["name"]
    assert client.get("/api/v1/health").json()["real_races"] == 0


def test_race_detail_has_what_the_gantt_needs(client: TestClient) -> None:
    race = client.get(RACE).json()
    assert race["laps"] == 50
    assert len(race["drivers"]) == 20
    assert race["models_ready"]
    assert race["engine_blocked"] is None
    assert [p["status"] for p in race["periods"]] == ["sc"]
    assert all(len(p) == 50 for p in race["positions"].values())
    assert any(s["places_lost"] and s["places_lost"] > 0 for s in race["stops"])


def test_simulation_is_repeatable_and_comparable(client: TestClient) -> None:
    body = {"driver": "S05", "strategy": PLAN}
    a = client.post(f"{RACE}/simulate", json=body).json()
    assert a == client.post(f"{RACE}/simulate", json=body).json()
    assert sum(a["positions"]) == pytest.approx(1.0, abs=1e-3)
    slow = {**body, "scenario": {"slow_stop_s": 30.0}}
    fast, late = client.post(f"{RACE}/compare", json={"runs": [body, slow]}).json()["outcomes"]
    assert late["position"]["value"] > fast["position"]["value"]


def test_recommendation_runs_as_a_job_with_progress(client: TestClient) -> None:
    advice = result(client, f"{RACE}/optimize", {"driver": "S04"})
    assert advice["windows"]
    assert advice["reasons"]
    assert advice["before"] is None
    job = client.post(f"{RACE}/optimize", json={"driver": "S04"}).json()
    assert job["state"] == "done"  # the same question is not computed twice
    with client.stream("GET", f"/api/v1/jobs/{job['job_id']}/events") as stream:
        assert '"state":"done"' in "".join(stream.iter_text())


def test_an_event_is_answered_from_its_lap_on(client: TestClient) -> None:
    scenario = {"events": [{"kind": "sc", "lap": 18, "laps": 4}]}
    advice = result(client, f"{RACE}/optimize", {"driver": "S04", "scenario": scenario})
    before = [s for s in advice["before"]["strategy"]["stops"] if s["lap"] < 18]
    after = [s for s in advice["plan"]["strategy"]["stops"] if s["lap"] < 18]
    assert before == after
    assert advice["reasons"][0].startswith("From lap 18 on")


def test_every_car_gets_a_recommendation(client: TestClient) -> None:
    advice = result(client, f"{RACE}/field")
    assert len(advice["drivers"]) == 20


def test_tyres_undercut_and_live_call(client: TestClient) -> None:
    tyres = client.get(f"{RACE}/tyres").json()
    soft = tyres["curves"][0]["curve"]
    assert all(p["low"] <= p["middle"] <= p["high"] for p in soft)
    body = {
        "gap_s": 1.0, "lap": 18, "ahead_compound": "MEDIUM", "ahead_age": 17,
        "behind_compound": "MEDIUM", "behind_age": 17,
    }  # fmt: skip
    near = client.post(f"{RACE}/undercut", json=body).json()["points"]
    far = client.post(f"{RACE}/undercut", json={**body, "gap_s": 6.0}).json()["points"]
    assert near[0]["chance"] > near[0]["chance_together"]
    assert near[0]["chance"] > far[0]["chance"]
    call = client.post(f"{RACE}/call", json={"driver": "S03", "lap": 15}).json()
    assert call["call"] in ("box now", "stay out", "extend", "no more stops")


@pytest.mark.parametrize(
    ("body", "status", "words"),
    [
        ({"driver": "ZZZ", "strategy": PLAN}, 404, "Pick a driver"),
        ({"driver": "S01", "strategy": {"start": "SOFT"}}, 422, "different compounds"),
        ({"driver": "S01", "strategy": PLAN, "simulations": 10**9}, 422, "limits"),
        ({"driver": "S01", "strategy": PLAN, "scenario": {"grid": 25}}, 422, "slot from 1 to 20"),
        ({"driver": "S01", "strategy": PLAN, "scenario": {"events": [{"kind": "sc", "lap": 77}]}},
         422, "past the end"),
    ],
)  # fmt: skip
def test_errors_say_what_to_do_next(
    client: TestClient, body: dict[str, Any], status: int, words: str
) -> None:
    answer = client.post(f"{RACE}/simulate", json=body)
    assert answer.status_code == status
    problem = answer.json()
    assert set(problem) == {"error", "next_step"}
    assert words in problem["error"] + problem["next_step"]


def test_unknown_race_and_oversized_body(client: TestClient) -> None:
    assert client.get("/api/v1/races/2024-nowhere").status_code == 404
    huge = client.post(f"{RACE}/simulate", content=b"x" * 100_000)
    assert huge.status_code == 413


def test_published_backtest_is_served_without_local_results(client: TestClient) -> None:
    view = client.get("/api/v1/backtest").json()
    assert {r["group"] for r in view["strategy"]} == {"2024 and 2025", "2026"}


def test_the_dashboard_types_come_from_this_api(tmp_path: Path) -> None:
    """If this fails: run scripts/export_openapi.py, then `pnpm types` in frontend/."""
    published = json.loads((Path(__file__).parents[2] / "frontend" / "openapi.json").read_text())
    assert published == create_app(tmp_path).openapi()


def test_the_demo_circuit_is_served_as_invented(client: TestClient) -> None:
    summary = client.get("/api/v1/races").json()[0]
    assert summary["has_track"]
    track = client.get(f"/api/v1/races/{DEMO_RACE_ID}/track").json()
    assert track["is_synthetic"]
    assert len(track["x"]) == len(track["y"]) == len(track["z"]) == len(track["time"])
    outlines = client.get("/api/v1/outlines").json()
    assert [o["race_id"] for o in outlines] == [DEMO_RACE_ID]
    drivers = client.get(f"/api/v1/races/{DEMO_RACE_ID}").json()["drivers"]
    assert all(d["team_colour"] is None for d in drivers)
    assert not any(d["photo"] or d["car_photo"] for d in drivers)


def test_large_answers_are_compressed_and_progress_is_not(client: TestClient) -> None:
    detail = client.get(f"/api/v1/races/{DEMO_RACE_ID}")
    assert detail.headers["content-encoding"] == "gzip"
    job = client.post(f"/api/v1/races/{DEMO_RACE_ID}/prepare").json()
    with client.stream("GET", f"/api/v1/jobs/{job['job_id']}/events") as events:
        assert "content-encoding" not in events.headers
        assert any(line.startswith("data: ") for line in events.iter_lines())


def test_timing_has_every_lap_in_order(client: TestClient) -> None:
    timing = client.get(f"/api/v1/races/{DEMO_RACE_ID}/timing").json()
    detail = client.get(f"/api/v1/races/{DEMO_RACE_ID}").json()
    laps = {d["code"]: d["laps"] for d in detail["drivers"]}
    assert {c["driver"] for c in timing["cars"]} == set(laps)
    for car in timing["cars"]:
        assert len(car["marks"]) == laps[car["driver"]] + 1
        assert car["marks"] == sorted(car["marks"])
    assert timing["duration_s"] == max(c["marks"][-1] for c in timing["cars"])
    assert {(p["driver"], p["lap"]) for p in timing["pits"]} == {
        (s["driver"], s["lap"]) for s in detail["stops"]
    }
    assert all(p["enters_s"] < p["leaves_s"] for p in timing["pits"])
