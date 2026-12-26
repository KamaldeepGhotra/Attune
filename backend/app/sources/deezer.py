"""Deezer's free public API: artist search, "fans also like" links, and each artist's songs ranked by popularity."""

import logging
import threading
import time
from collections import deque

import httpx

from app.matching import base_title

logger = logging.getLogger(__name__)

DEEZER_API_BASE = "https://api.deezer.com"
TIMEOUT_SECONDS = 8
QUOTA_ERROR_CODE = 4


class DeezerUnavailable(Exception):
    """Deezer couldn't be reached or refused the request (as opposed to "no such artist")."""


class RateLimiter:
    """Allow at most max_calls in any rolling window of period seconds, across all threads."""

    def __init__(self, max_calls: int, period: float):
        self.max_calls = max_calls
        self.period = period
        self._calls: deque[float] = deque()
        self._lock = threading.Lock()

    def acquire(self) -> None:
        with self._lock:
            now = time.monotonic()
            while self._calls and self._calls[0] <= now - self.period:
                self._calls.popleft()
            if len(self._calls) >= self.max_calls:
                time.sleep(self._calls[0] + self.period - now)
                now = time.monotonic()
                self._calls.popleft()
            self._calls.append(now)


# Deezer allows about 50 calls per 5 seconds per IP (measured 2026-11-20); stay under it.
_limiter = RateLimiter(45, 5.0)
# Background work (topping up a user's reserve) is also held to a smaller share, so the page a user is
# waiting for never queues behind it.
_background_limiter = RateLimiter(15, 5.0)
_thread_role = threading.local()


def mark_background_thread() -> None:
    """Call at the start of a background worker thread: its Deezer calls then use the background budget."""
    _thread_role.background = True


def _get(path: str, params: dict | None = None) -> dict | None:
    """The response body, or None if Deezer failed (network error, server error, or still over quota)."""
    for attempt in range(2):
        if getattr(_thread_role, "background", False):
            _background_limiter.acquire()
        _limiter.acquire()
        try:
            response = httpx.get(f"{DEEZER_API_BASE}{path}", params=params, timeout=TIMEOUT_SECONDS)
            response.raise_for_status()
            body = response.json()
        except (httpx.HTTPError, ValueError) as error:
            logger.warning("Deezer request %s failed: %s", path, error)
            return None
        if body.get("error", {}).get("code") == QUOTA_ERROR_CODE and attempt == 0:
            time.sleep(1)
            continue
        return None if "error" in body else body
    return None


def _artist_summary(artist: dict) -> dict:
    return {"id": artist["id"], "name": artist["name"], "nb_fan": artist.get("nb_fan", 0)}


def search_artist(name: str) -> dict | None:
    """The exact-name match with the most fans, so a same-named tiny artist isn't picked by mistake."""
    body = _get("/search/artist", {"q": name, "limit": 10})
    if body is None:
        raise DeezerUnavailable(name)
    results = body.get("data", [])
    exact = [artist for artist in results if artist.get("name", "").lower() == name.lower()]
    if not exact:
        return None
    return _artist_summary(max(exact, key=lambda artist: artist.get("nb_fan", 0)))


def get_artist(artist_id: int) -> dict | None:
    body = _get(f"/artist/{artist_id}")
    return _artist_summary(body) if body else None


def related_artists(artist_id: int) -> list[dict]:
    return [_artist_summary(artist) for artist in (_get(f"/artist/{artist_id}/related", {"limit": 25}) or {}).get("data", [])]


def top_songs(artist_id: int, limit: int = 50) -> list[dict]:
    return (_get(f"/artist/{artist_id}/top", {"limit": limit}) or {}).get("data", [])


def track_details(deezer_id: int) -> dict | None:
    """One song's full details, including its ISRC (the industry ID used to find it elsewhere)."""
    return _get(f"/track/{deezer_id}")


def track_by_isrc(isrc: str) -> dict | None:
    return _get(f"/track/isrc:{isrc}")


def search_song(artist: str, title: str) -> dict | None:
    """The most popular version of this song, or None. artist may credit several people ("Future, Metro Boomin")."""
    results = (_get("/search", {"q": f"{artist} {title}", "limit": 5}) or {}).get("data", [])
    wanted = base_title(title)
    matches = [song for song in results if base_title(song["title"]) == wanted and song["artist"]["name"].lower() in artist.lower()]
    return max(matches, key=lambda song: song.get("rank", 0), default=None)
