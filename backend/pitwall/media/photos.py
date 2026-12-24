"""Photographs from Wikimedia Commons, from the hand-checked list in configs/media.yaml."""

import io
import json
import time
import unicodedata
from collections.abc import Callable, Iterator, Sequence
from functools import cache
from pathlib import Path
from typing import Annotated, Any, Literal

import httpx
import structlog
import yaml
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field

from pitwall.config import config_dir
from pitwall.data.errors import DataError, ProviderUnavailableError
from pitwall.data.http import RETRY_STATUSES, RateLimiter

log = structlog.get_logger(__name__)
API = "https://commons.wikimedia.org/w/api.php"
# Without contact details, which we do not give on behalf of the user, Wikimedia allows 10 a minute.
USER_AGENT = "pitwall-sim/1.1 (unofficial open-source research tool)"
API_LIMITS = [(1, 6.5)]
FILE_LIMITS = [(2, 1.0)]
BATCH = 50
ATTEMPTS = 4

Kind = Literal["driver", "car", "circuit"]
Share = Annotated[float, Field(ge=0, le=1)]
# Standard thumbnail widths of Wikimedia. Others are refused.
SOURCE_WIDTH: dict[Kind, int] = {"driver": 960, "car": 1280, "circuit": 1920}


class Photo(BaseModel):
    """One picture somebody has looked at. `sha1` ties the entry to exactly that file."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Kind
    key: str
    shows: str
    file: str
    author: str
    licence: str
    licence_url: str | None = None
    page: str
    sha1: str
    # Square around head and shoulders: left, top and side, as shares of the picture's width.
    crop: tuple[Share, Share, Share] | None = None
    # Which part stays in view when a wide picture is cut, from 0 (top) to 1 (bottom).
    focus: Share = 0.5


class PhotoSourceError(ProviderUnavailableError):
    """Wikimedia could not be reached."""


def slug(text: str) -> str:
    plain = unicodedata.normalize("NFD", text.lower()).encode("ascii", "ignore").decode()
    return "-".join("".join(c if c.isalnum() else " " for c in plain).split())


@cache
def photos() -> tuple[Photo, ...]:
    raw: dict[Kind, dict[str, dict[str, Any]]] = yaml.safe_load(
        (config_dir() / "media.yaml").read_text()
    )
    return tuple(
        Photo(kind=kind, key=key, **entry)
        for kind, entries in raw.items()
        for key, entry in entries.items()
    )


class PhotoStore:
    """WebP copies in the data folder, named after what they show."""

    def __init__(self, root: Path) -> None:
        self._folder = root / "media"

    def path(self, kind: str, name: str) -> Path:
        return self._folder / kind / f"{name}.webp"

    def has(self, photo: Photo) -> bool:
        mark = self._folder / photo.kind / f"{photo.key}.sha1"
        return mark.exists() and mark.read_text() == photo.sha1

    def put(self, photo: Photo, content: bytes) -> None:
        folder = self._folder / photo.kind
        folder.mkdir(parents=True, exist_ok=True)
        with Image.open(io.BytesIO(content)) as opened:
            picture = opened.convert("RGB")
        for name, copy in _copies(photo, picture):
            copy.save(folder / f"{photo.key}-{name}.webp", quality=80, method=6)
        # Written last: a picture without its mark is fetched again.
        (folder / f"{photo.key}.sha1").write_text(photo.sha1)


def _copies(photo: Photo, picture: Image.Image) -> Iterator[tuple[str, Image.Image]]:
    def within(source: Image.Image, width: int) -> Image.Image:
        copy = source.copy()
        copy.thumbnail((width, 4 * width), Image.Resampling.LANCZOS)
        return copy

    if photo.kind == "driver":
        left, top, side = photo.crop or (0.0, 0.0, 1.0)
        edge = picture.width
        square = (left * edge, top * edge, (left + side) * edge, (top + side) * edge)
        yield "small", picture.crop(square).resize((192, 192), Image.Resampling.LANCZOS)
        yield "large", within(picture, 720)
    else:
        yield "small", within(picture, 560)
        yield "large", within(picture, 1600 if photo.kind == "circuit" else 1200)


class Commons:
    """One request after the other, in standard sizes, as Wikimedia asks."""

    def __init__(
        self,
        *,
        transport: httpx.BaseTransport | None = None,
        api_limiter: RateLimiter | None = None,
        file_limiter: RateLimiter | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._http = httpx.Client(
            headers={"User-Agent": USER_AGENT},
            timeout=httpx.Timeout(60.0, connect=8.0),
            transport=transport,
            follow_redirects=True,
        )
        self._api, self._files = (
            api_limiter or RateLimiter(API_LIMITS),
            file_limiter or RateLimiter(FILE_LIMITS),
        )
        self._sleep = sleep

    def _get(self, url: str, limiter: RateLimiter, params: dict[str, str] | None = None) -> bytes:
        reason = ""
        for attempt in range(1, ATTEMPTS + 1):
            limiter.wait()
            try:
                answer = self._http.get(url, params=params)
            except httpx.TransportError as error:
                reason = type(error).__name__
                self._sleep(2.0**attempt)
                continue
            if answer.status_code in RETRY_STATUSES:
                reason = f"HTTP {answer.status_code}"
                wait = answer.headers.get("Retry-After", "")
                self._sleep(float(wait) if wait.isdigit() else 2.0**attempt)
                continue
            if answer.is_error:
                reason = f"HTTP {answer.status_code}"
                break
            return answer.content
        raise PhotoSourceError(
            f"Wikimedia Commons did not answer: {reason}.",
            "Try again later. Pictures already stored still work.",
        )

    def addresses(self, wanted: Sequence[Photo], width: int) -> dict[str, tuple[str, str]]:
        """Address of the resized file and SHA-1 of the original, by file name."""
        found: dict[str, tuple[str, str]] = {}
        for start in range(0, len(wanted), BATCH):
            params = {
                "action": "query",
                "format": "json",
                "formatversion": "2",
                "prop": "imageinfo",
                "iiprop": "url|sha1",
                "iiurlwidth": str(width),
                "titles": "|".join(f"File:{p.file}" for p in wanted[start : start + BATCH]),
            }
            for page in json.loads(self._get(API, self._api, params))["query"]["pages"]:
                if info := page.get("imageinfo"):
                    name = page["title"].removeprefix("File:")
                    found[name] = (info[0]["thumburl"], info[0]["sha1"])
        return found

    def file(self, address: str) -> bytes:
        return self._get(address, self._files)


def fetch_photos(
    root: Path,
    source: Commons | None = None,
    announce: Callable[[int], None] = lambda _total: None,
) -> Iterator[tuple[Photo, str]]:
    """Download every listed picture that is missing. Yields it and "stored", or what is wrong."""
    store, commons = PhotoStore(root), source or Commons()
    wanted = [p for p in photos() if not store.has(p)]
    announce(len(wanted))
    for kind, width in SOURCE_WIDTH.items():
        own = [p for p in wanted if p.kind == kind]
        known = commons.addresses(own, width) if own else {}
        for photo in own:
            address, sha1 = known.get(photo.file, ("", ""))
            if not address:
                yield photo, "no longer on Wikimedia Commons"
            elif sha1 != photo.sha1:
                # Another picture under the same name might show another person.
                yield photo, "changed since it was checked, so it is left out"
            else:
                try:
                    store.put(photo, commons.file(address))
                except (OSError, DataError) as error:
                    log.warning("no photo", photo=photo.key, reason=str(error))
                    yield photo, "could not be read"
                else:
                    yield photo, "stored"
