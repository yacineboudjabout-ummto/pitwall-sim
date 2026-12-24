"""Photographs. Wikimedia is played by a small stand-in: nothing is downloaded."""

import io
import json
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from pitwall.api.app import create_app
from pitwall.config import circuits
from pitwall.media import photos as module
from pitwall.media.photos import Commons, Photo, PhotoStore, fetch_photos, photos, slug
from tests.unit.helpers import no_wait

FREE = ("CC0", "CC BY ", "CC BY-SA ", "Public domain")


def sample(kind: str = "driver", key: str = "a-driver", sha1: str = "abc") -> Photo:
    return Photo(
        kind=kind,  # type: ignore[arg-type]
        key=key,
        shows="A Driver",
        file=f"{key}.jpg",
        author="An Author",
        licence="CC BY 4.0",
        page="https://commons.wikimedia.org/wiki/File:x",
        sha1=sha1,
        crop=(0.25, 0.0, 0.5) if kind == "driver" else None,
    )


def picture(width: int = 960, height: int = 1200) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), "red").save(buffer, "JPEG")
    return buffer.getvalue()


def wikimedia(sha1: str = "abc", *, refuse_first: bool = False) -> tuple[Commons, list[httpx.URL]]:
    asked: list[httpx.URL] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request.url)
        if refuse_first and len(asked) == 1:
            return httpx.Response(429, headers={"Retry-After": "26"})
        if request.url.path.endswith("api.php"):
            pages = [
                {
                    "title": title,
                    "imageinfo": [
                        {"thumburl": "https://upload.example/x.jpg", "sha1": sha1},
                    ],
                }
                for title in request.url.params["titles"].split("|")
            ]
            return httpx.Response(200, json={"query": {"pages": pages}})
        return httpx.Response(200, content=picture())

    slept: list[float] = []
    source = Commons(
        transport=httpx.MockTransport(answer),
        api_limiter=no_wait(),
        file_limiter=no_wait(),
        sleep=slept.append,
    )
    return source, asked


@pytest.fixture
def listed(monkeypatch: pytest.MonkeyPatch) -> Callable[[tuple[Photo, ...]], None]:
    return lambda own: monkeypatch.setattr(module, "photos", lambda: own)


def test_the_list_is_complete_and_free() -> None:
    known = photos()
    assert len({(p.kind, p.key) for p in known}) == len(known)
    for p in known:
        assert p.licence.startswith(FREE), p.key
        assert p.author, p.key
        assert "provided" not in p.author, p.key
        assert p.page.startswith("https://commons.wikimedia.org/"), p.key
        assert len(p.sha1) == 40, p.key
        assert p.key == slug(p.key)
        assert (p.crop is not None) == (p.kind == "driver")
        if p.kind == "circuit":
            assert p.key in circuits()


def test_a_picture_is_stored_once_in_two_sizes(
    tmp_path: Path, listed: Callable[[tuple[Photo, ...]], None]
) -> None:
    listed((sample(), sample("circuit", "monza")))
    source, asked = wikimedia()
    assert [result for _, result in fetch_photos(tmp_path, source)] == ["stored", "stored"]
    store = PhotoStore(tmp_path)
    with Image.open(store.path("driver", "a-driver-small")) as face:
        assert face.size == (192, 192)
    with Image.open(store.path("circuit", "monza-large")) as wide:
        assert wide.width == 960
    before = len(asked)
    assert list(fetch_photos(tmp_path, source)) == []
    assert len(asked) == before


def test_a_file_that_changed_is_never_shown(
    tmp_path: Path, listed: Callable[[tuple[Photo, ...]], None]
) -> None:
    listed((sample(sha1="the-one-that-was-checked"),))
    source, _ = wikimedia(sha1="another-picture")
    [(photo, result)] = fetch_photos(tmp_path, source)
    assert "changed" in result
    assert not PhotoStore(tmp_path).has(photo)


def test_a_busy_server_is_given_the_time_it_asks_for(
    tmp_path: Path, listed: Callable[[tuple[Photo, ...]], None]
) -> None:
    listed((sample(),))
    source, asked = wikimedia(refuse_first=True)
    assert [r for _, r in fetch_photos(tmp_path, source)] == ["stored"]
    assert len(asked) == 3
    assert asked[0].params["iiurlwidth"] == "960"


def test_the_api_serves_stored_pictures_with_their_credit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    own = sample()
    monkeypatch.setattr("pitwall.api.engine.photos", lambda: (own, sample(key="not-stored")))
    PhotoStore(tmp_path).put(own, picture())
    client = TestClient(create_app(tmp_path))
    answer = client.get("/api/v1/media").json()
    assert answer["missing"] == 1
    [shown] = answer["photos"]
    assert (shown["author"], shown["licence"]) == ("An Author", "CC BY 4.0")
    image = client.get(shown["small"])
    assert image.headers["content-type"] == "image/webp"
    assert "immutable" in image.headers["cache-control"]
    missing = client.get("/api/v1/media/driver/nobody-small.webp")
    assert missing.status_code == 404
    assert "media fetch" in json.dumps(missing.json())


def test_the_published_credits_name_every_photograph() -> None:
    """If this fails: run scripts/photo_credits.py."""
    credits = (Path(__file__).parents[2] / "docs" / "images" / "CREDITS.md").read_text()
    for p in photos():
        assert f"[{p.author}]({p.page})" in credits, p.key
