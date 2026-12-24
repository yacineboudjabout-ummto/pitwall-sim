import pandas as pd
import pytest

from pitwall.data.errors import SchemaError
from pitwall.data.schema import SCHEMAS, make_table

STINT = {
    "race_id": "r", "driver_number": 1, "stint": 1, "lap_start": 1, "lap_end": 10,
    "compound": "SOFT", "tyre_age_at_start": 0, "source": "synthetic",
}  # fmt: skip


def test_valid_rows_get_the_declared_types() -> None:
    frame = make_table("stints", [STINT])
    assert str(frame["lap_end"].dtype) == "Int64"


def test_empty_tables_keep_their_columns_and_types() -> None:
    for name, schema in SCHEMAS.items():
        assert list(make_table(name, []).columns) == list(schema.columns)


def test_times_are_utc_microseconds() -> None:
    row = {
        "race_id": "r", "time": "2024-12-08T13:00:00.5+00:00", "air_temp_c": 20, "track_temp_c": None,
        "humidity_pct": 50, "pressure_hpa": 1000, "is_raining": False, "wind_speed_ms": 1,
        "wind_direction_deg": 0, "source": "synthetic",
    }  # fmt: skip
    frame = make_table("weather", [row, {**row, "time": "2024-12-08T13:01:00+00:00"}])
    assert str(frame["time"].dtype) == "datetime64[us, UTC]"
    assert pd.isna(frame["track_temp_c"].iloc[0])


@pytest.mark.parametrize(
    "bad",
    [{"compound": "PURPLE"}, {"lap_start": 0}, {"source": "somewhere"}, {"driver_number": None}],
)
def test_bad_values_are_rejected(bad: dict[str, object]) -> None:
    with pytest.raises(SchemaError):
        make_table("stints", [{**STINT, **bad}])


def test_duplicate_keys_are_rejected() -> None:
    with pytest.raises(SchemaError):
        make_table("stints", [STINT, STINT])


def test_missing_columns_are_named() -> None:
    with pytest.raises(SchemaError, match="compound"):
        make_table("stints", pd.DataFrame([STINT]).drop(columns="compound"))


def test_backwards_stints_are_rejected_but_zero_lap_ones_are_not() -> None:
    make_table("stints", [{**STINT, "lap_start": 5, "lap_end": 4}])
    with pytest.raises(SchemaError, match="stint_runs_forward"):
        make_table("stints", [{**STINT, "lap_start": 5, "lap_end": 3}])
