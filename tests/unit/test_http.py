from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

from pitwall.data.errors import ProviderUnavailableError
from pitwall.data.http import ApiClient, RateLimiter, RawCache


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def client(
    handler: Callable[[httpx.Request], httpx.Response], clock: FakeClock | None = None
) -> ApiClient:
    clock = clock or FakeClock()
    limiter = RateLimiter([(3, 1.0), (30, 60.0)], clock, clock.sleep)
    transport = httpx.MockTransport(handler)
    return ApiClient("test", "https://api.test", limiter, transport=transport, sleep=clock.sleep)


def test_rate_limiter_never_exceeds_any_window() -> None:
    clock = FakeClock()
    limiter = RateLimiter([(3, 1.0), (30, 60.0)], clock, clock.sleep)
    sent = []
    for _ in range(100):
        limiter.wait()
        sent.append(clock.now)
    for count, seconds in [(3, 1.0), (30, 60.0)]:
        assert all(b - a >= seconds - 1e-9 for a, b in zip(sent, sent[count:], strict=False))


def test_retries_rate_limits_and_server_errors() -> None:
    answers = iter([httpx.Response(429), httpx.Response(503), httpx.Response(200, json=[1])])
    assert client(lambda _: next(answers)).get_json("/x") == [1]


def test_honours_retry_after() -> None:
    clock = FakeClock()
    answers = iter([httpx.Response(429, headers={"Retry-After": "7"}), httpx.Response(200, json=1)])
    client(lambda _: next(answers), clock).get_json("/x")
    assert clock.now >= 7


def test_not_found_is_an_empty_answer_not_an_error() -> None:
    assert client(lambda _: httpx.Response(404, json={"detail": "none"})).get_json("/x") is None


def test_gives_up_quickly_when_the_host_refuses_connections() -> None:
    calls = 0

    def refuse(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        raise httpx.ConnectTimeout("blocked", request=request)

    with pytest.raises(ProviderUnavailableError, match="Check your connection"):
        client(refuse).get_json("/x")
    assert calls == 2


def test_client_errors_are_not_retried() -> None:
    calls = []

    def reject(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(400)

    with pytest.raises(ProviderUnavailableError, match="HTTP 400"):
        client(reject).get_json("/x")
    assert len(calls) == 1


def test_raw_cache_round_trip_and_expiry(tmp_path: Path) -> None:
    cache = RawCache(tmp_path)
    assert cache.get("a/b") is None
    cache.put("a/b", [])
    assert cache.get("a/b") == []
    assert cache.get("a/b", max_age_s=-1) is None
