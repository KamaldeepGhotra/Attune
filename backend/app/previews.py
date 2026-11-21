import logging

import httpx

from app.matching import base_title, is_same_song

logger = logging.getLogger(__name__)

DEEZER_API_BASE = "https://api.deezer.com"
TIMEOUT_SECONDS = 5


def _get_json(path: str, params: dict | None = None) -> dict:
    try:
        response = httpx.get(f"{DEEZER_API_BASE}{path}", params=params, timeout=TIMEOUT_SECONDS)
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError) as error:
        logger.warning("Deezer request %s failed: %s", path, error)
        return {}


def find_preview_url(isrc: str | None, title: str, artist: str) -> str | None:
    """Return a 30-second Deezer preview URL for the song, or None if no reliable match exists."""
    if isrc:
        preview = _get_json(f"/track/isrc:{isrc}").get("preview")
        if preview:
            return preview

    wanted_title = base_title(title)
    hits = _get_json("/search", params={"q": f"{title} {artist}", "limit": 5}).get("data", [])
    for hit in hits:
        # Only accept the same artist, so covers and karaoke versions never play instead.
        same_artist = hit.get("artist", {}).get("name", "").lower() == artist.lower()
        if same_artist and is_same_song(base_title(hit.get("title", "")), wanted_title) and hit.get("preview"):
            return hit["preview"]
    return None
