"""ListenBrainz "labs": songs people play in the same sitting as a given song. Free and experimental, so callers must
cope with getting nothing. Only song titles and artist names are sent, never anything about the user."""

import logging
from collections.abc import Callable

import httpx

logger = logging.getLogger(__name__)

LABS_BASE = "https://labs.api.listenbrainz.org"
ALGORITHM = "session_based_days_7500_session_300_contribution_5_threshold_15_limit_50_skip_30"
BATCH_SIZE = 25  # small, so the batches run side by side
TIMEOUT_SECONDS = 15

SongName = tuple[str, str]  # (artist, title)
Similar = tuple[str, str, float]  # (artist, title, 0-1 score against the closest song)
_similar: dict[SongName, list[Similar]] = {}


def clear_memory() -> None:
    _similar.clear()


def _post(path: str, body: list[dict]) -> list[dict] | None:
    try:
        response = httpx.post(f"{LABS_BASE}/{path}/json", json=body, timeout=TIMEOUT_SECONDS)
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError) as error:
        logger.warning("ListenBrainz %s failed: %s", path, error)
        return None


def _fetch(songs: list[SongName]) -> dict[SongName, list[Similar]]:
    """One batch. Songs whose request failed are left out, so they're tried again next time."""
    found = _post("acr-lookup", [{"artist_credit_name": artist, "recording_name": title} for artist, title in songs])
    if found is None:
        return {}
    song_of: dict[str, list[SongName]] = {}
    for item in found:
        if item.get("recording_mbid"):
            song_of.setdefault(item["recording_mbid"], []).append(songs[item["index"]])
    result: dict[SongName, list[Similar]] = {song: [] for song in songs}
    if not song_of:
        return result
    rows = _post("similar-recordings", [{"recording_mbids": list(song_of), "algorithm": ALGORITHM}])
    if rows is None:
        return {song: [] for song in songs if not any(song in matched for matched in song_of.values())}
    for mbid, matched in song_of.items():
        similar = [row for row in rows if row.get("reference_mbid") == mbid and row.get("recording_name") and row.get("artist_credit_name")]
        closest = max((row["score"] for row in similar), default=1)
        for song in matched:
            result[song] = [(row["artist_credit_name"], row["recording_name"], row["score"] / closest) for row in similar]
    return result


def similar_songs(songs: list[SongName], run: Callable) -> dict[SongName, list[Similar]]:
    """Songs played alongside each of these. Remembered until the app restarts."""
    missing = [song for song in dict.fromkeys(songs) if song not in _similar]
    batches = [missing[start : start + BATCH_SIZE] for start in range(0, len(missing), BATCH_SIZE)]
    for fetched in run(_fetch, batches):
        _similar.update(fetched)
    return {song: _similar[song] for song in songs if song in _similar}
