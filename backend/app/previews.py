import logging

import httpx

logger = logging.getLogger(__name__)

DEEZER_API_BASE = "https://api.deezer.com"
TIMEOUT_SECONDS = 5


def _base_title(title: str) -> str:
    # "Song (feat. X)" and "Song - Radio Edit" are the same song for matching purposes.
    title = title.lower()
    for marker in (" (feat", " (with", " - "):
        title = title.split(marker)[0]
    return title.strip()


def _is_same_song(candidate_title: str, wanted_title: str) -> bool:
    # "Stubborn Love (Live ...)" is the same song as "Stubborn Love"; "Lovely" is not the same song as "Love".
    if not candidate_title.startswith(wanted_title):
        return False
    rest = candidate_title[len(wanted_title):]
    return rest == "" or rest.startswith((" (", " ["))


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

    wanted_title = _base_title(title)
    hits = _get_json("/search", params={"q": f"{title} {artist}", "limit": 5}).get("data", [])
    for hit in hits:
        # Only accept the same artist, so covers and karaoke versions never play instead.
        same_artist = hit.get("artist", {}).get("name", "").lower() == artist.lower()
        if same_artist and _is_same_song(_base_title(hit.get("title", "")), wanted_title) and hit.get("preview"):
            return hit["preview"]
    return None
