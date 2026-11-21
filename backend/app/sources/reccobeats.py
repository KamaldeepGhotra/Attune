"""ReccoBeats: free audio features (energy, mood, tempo…) for Spotify songs, which Spotify no longer provides."""

import logging

import httpx

logger = logging.getLogger(__name__)

AUDIO_FEATURES_URL = "https://api.reccobeats.com/v1/audio-features"
BATCH_SIZE = 40
TIMEOUT_SECONDS = 10
FEATURE_KEYS = ("energy", "valence", "danceability", "acousticness", "tempo", "instrumentalness", "speechiness")


def get_audio_features(spotify_ids: list[str]) -> dict[str, dict]:
    """Features keyed by Spotify ID. Songs ReccoBeats doesn't know, or any failure, are simply missing."""
    features: dict[str, dict] = {}
    for start in range(0, len(spotify_ids), BATCH_SIZE):
        batch = spotify_ids[start : start + BATCH_SIZE]
        try:
            response = httpx.get(AUDIO_FEATURES_URL, params={"ids": ",".join(batch)}, timeout=TIMEOUT_SECONDS)
            response.raise_for_status()
            items = response.json().get("content", [])
        except (httpx.HTTPError, ValueError) as error:
            logger.warning("ReccoBeats request failed: %s", error)
            continue
        for item in items:
            spotify_id = (item.get("href") or "").rstrip("/").rsplit("/", 1)[-1]
            if spotify_id:
                features[spotify_id] = {key: item.get(key) for key in FEATURE_KEYS}
    return features


def lookup_by_isrc(isrcs: list[str]) -> dict[str, dict]:
    """For each ISRC ReccoBeats knows: {"spotify_id": ..., "features": {...}}. This is how feed songs get their
    Spotify ID without Spotify's search, which has a low rate limit."""
    found: dict[str, dict] = {}
    for start in range(0, len(isrcs), BATCH_SIZE):
        batch = isrcs[start : start + BATCH_SIZE]
        try:
            response = httpx.get(AUDIO_FEATURES_URL, params={"ids": ",".join(batch)}, timeout=TIMEOUT_SECONDS)
            response.raise_for_status()
            items = response.json().get("content", [])
        except (httpx.HTTPError, ValueError) as error:
            logger.warning("ReccoBeats ISRC lookup failed: %s", error)
            continue
        for item in items:
            spotify_id = (item.get("href") or "").rstrip("/").rsplit("/", 1)[-1]
            if item.get("isrc") and spotify_id:
                found[item["isrc"]] = {"spotify_id": spotify_id, "features": {key: item.get(key) for key in FEATURE_KEYS}}
    return found
