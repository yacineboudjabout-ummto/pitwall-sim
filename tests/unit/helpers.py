"""Shared test helpers."""

from pitwall.data.http import RateLimiter


def no_wait() -> RateLimiter:
    """A limiter whose sleep moves a fake clock, so tests never really wait."""
    now = [0.0]

    def sleep(seconds: float) -> None:
        now[0] += seconds

    return RateLimiter([(1, 0.001)], lambda: now[0], sleep)
