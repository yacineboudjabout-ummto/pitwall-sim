"""Derive track status periods and lap labels from race-control messages."""

import re
from dataclasses import dataclass
from datetime import datetime
from itertools import pairwise
from typing import Any

import pandas as pd

from pitwall.data.schema import TRACK_STATUSES

# "CHEQUERED FLAG" contains "RED FLAG", so the match is anchored.
_RED = re.compile(r"^RED FLAG\b")
_VSC_DEPLOYED = re.compile(r"^(VIRTUAL SAFETY CAR|VSC) DEPLOYED")
_VSC_ENDING = re.compile(r"^(VIRTUAL SAFETY CAR|VSC) ENDING")
_SC_DEPLOYED = re.compile(r"^SAFETY CAR DEPLOYED")
_SC_ENDING = re.compile(r"^SAFETY CAR IN THIS LAP")
_PRIORITY = {status: i for i, status in enumerate(TRACK_STATUSES)}


@dataclass(frozen=True)
class Period:
    status: str
    start: datetime
    end: datetime


def track_periods(messages: list[dict[str, Any]]) -> list[Period]:
    """Non-overlapping, non-green periods between the race start and the chequered flag.

    `messages` need the keys time, category, flag, scope, sector and message.
    """
    events = sorted(messages, key=lambda m: m["time"])
    started = next((m["time"] for m in events if m["message"] == "SESSION STARTED"), None)
    finished = next(
        (
            m["time"]
            for m in events
            if m["flag"] == "CHEQUERED" or m["message"] == "SESSION FINISHED"
        ),
        None,
    )
    if started is None or finished is None:
        return []

    raw: list[Period] = []
    open_since: dict[str, datetime] = {}

    def close(key: str, end: datetime) -> None:
        begin = open_since.pop(key, None)
        if begin is not None and end > begin:
            status = "yellow" if key.startswith("yellow") else key
            raw.append(Period(status, begin, end))

    for m in events:
        now, text, flag = m["time"], m["message"], m["flag"]
        if not started <= now < finished:
            continue
        if text == "SESSION ABORTED" or (_RED.match(text) and m["category"] == "Flag"):
            for key in list(open_since):
                if key != "red":
                    close(key, now)
            open_since.setdefault("red", now)
        elif text == "SESSION STARTED":
            close("red", now)
        elif _SC_DEPLOYED.match(text):
            close("vsc", now)
            open_since.setdefault("sc", now)
        elif _VSC_DEPLOYED.match(text):
            open_since.setdefault("vsc", now)
        elif flag in ("CLEAR", "GREEN") and m["scope"] == "Track":
            # Ends an SC or VSC. A red flag only ends when the session restarts.
            for key in list(open_since):
                if key != "red":
                    close(key, now)
        elif flag == "CLEAR" and m["scope"] == "Sector":
            close(f"yellow-{m['sector']}", now)
        elif flag in ("YELLOW", "DOUBLE YELLOW"):
            open_since.setdefault(f"yellow-{m['sector']}", now)
    for key in list(open_since):
        close(key, finished)
    return _flatten(raw)


def _flatten(raw: list[Period]) -> list[Period]:
    """Resolve overlaps by keeping the most severe status, then join neighbours."""
    edges = sorted({t for p in raw for t in (p.start, p.end)})
    result: list[Period] = []
    for begin, end in pairwise(edges):
        active = [p.status for p in raw if p.start <= begin and p.end >= end]
        if not active:
            continue
        status = max(active, key=_PRIORITY.__getitem__)
        if result and result[-1].status == status and result[-1].end == begin:
            result[-1] = Period(status, result[-1].start, end)
        else:
            result.append(Period(status, begin, end))
    return result


def status_between(periods: list[Period], start: datetime, end: datetime) -> str:
    """The most severe status that touches the interval."""
    touching = [p.status for p in periods if p.start < end and p.end > start]
    return max(touching, key=_PRIORITY.__getitem__, default="green")


def leader_lap_at(leader_starts: "pd.Series[Any]", when: datetime) -> int:
    """Race lap at a time. `leader_starts` maps lap number to its earliest start, ascending."""
    begun = leader_starts[leader_starts <= pd.Timestamp(when)]
    return int(begun.index[-1]) if len(begun) else 1
