"""HTTP client with throttling, retries and an on-disk cache of raw responses."""

import gzip
import json
import random
import threading
import time
from collections import deque
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import httpx
import structlog

from pitwall.data.errors import ProviderUnavailableError

log = structlog.get_logger(__name__)
USER_AGENT = "pitwall-sim/0.1 (unofficial open-source research tool)"
RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
QueryParams = Sequence[tuple[str, str]]


class RateLimiter:
    """Blocks until a request fits every (count, seconds) window."""

    def __init__(
        self,
        limits: Sequence[tuple[int, float]],
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._limits = tuple(limits)
        self._clock = clock
        self._sleep = sleep
        self._sent: deque[float] = deque(maxlen=max(count for count, _ in limits))
        self._lock = threading.Lock()

    def wait(self) -> None:
        with self._lock:
            while (delay := self._delay(self._clock())) > 0:
                self._sleep(delay)
            self._sent.append(self._clock())

    def _delay(self, now: float) -> float:
        delay = 0.0
        for count, seconds in self._limits:
            if len(self._sent) >= count:
                delay = max(delay, self._sent[-count] + seconds - now)
        return delay


class RawCache:
    """Raw JSON responses, gzipped, one file per key."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def _path(self, key: str) -> Path:
        return self._root / f"{key}.json.gz"

    def has(self, key: str) -> bool:
        return self._path(key).exists()

    def get(self, key: str, max_age_s: float | None = None) -> Any | None:
        path = self._path(key)
        if not path.exists():
            return None
        if max_age_s is not None and time.time() - path.stat().st_mtime > max_age_s:
            return None
        return json.loads(gzip.decompress(path.read_bytes()))

    def put(self, key: str, value: Any) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".part")
        partial.write_bytes(gzip.compress(json.dumps(value).encode()))
        partial.replace(path)


class ApiClient:
    def __init__(
        self,
        source: str,
        base_url: str,
        limiter: RateLimiter,
        *,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        max_attempts: int = 5,
    ) -> None:
        self._source = source
        self._limiter = limiter
        self._sleep = sleep
        self._max_attempts = max_attempts
        self._http = httpx.Client(
            base_url=base_url,
            headers={"User-Agent": USER_AGENT},
            timeout=httpx.Timeout(60.0, connect=4.0),
            transport=transport,
            follow_redirects=True,
        )

    def get_json(self, path: str, params: QueryParams = ()) -> Any | None:
        """Return the parsed body, or None when the API answers 404."""
        reason = "no attempt made"
        for attempt in range(1, self._max_attempts + 1):
            self._limiter.wait()
            try:
                response = self._http.get(path, params=list(params))
            except (httpx.ConnectError, httpx.ConnectTimeout) as error:
                # A host that refuses connections rarely recovers within seconds.
                reason = f"cannot connect ({type(error).__name__})"
                if attempt >= 2:
                    break
                self._sleep(1.0)
                continue
            except httpx.TransportError as error:
                reason = type(error).__name__
                self._sleep(self._backoff(attempt, None))
                continue
            if response.status_code == 404:
                return None
            if response.status_code in RETRY_STATUSES:
                reason = f"HTTP {response.status_code}"
                delay = self._backoff(attempt, response.headers.get("Retry-After"))
                log.warning("retrying", source=self._source, reason=reason, delay_s=round(delay, 1))
                self._sleep(delay)
                continue
            if response.is_error:
                reason = f"HTTP {response.status_code}"
                break
            return response.json()
        raise ProviderUnavailableError(
            f"{self._source} did not answer: {reason}.",
            "Check your connection and try again. Races already fetched still work.",
        )

    @staticmethod
    def _backoff(attempt: int, retry_after: str | None) -> float:
        if retry_after is not None and retry_after.isdigit():
            return float(retry_after)
        return float(min(60, 2**attempt)) + random.uniform(0, 1)  # noqa: S311
