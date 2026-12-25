"""Where the "fans also like" walk starts: the artists a user (or a playlist, or a vibe) is built around."""

import logging
from dataclasses import dataclass

import httpx

from app.spotify.client import get_my_playlists, get_playlist_tracks, get_recently_played_tracks, get_saved_tracks, get_top_artists

logger = logging.getLogger(__name__)

MIN_SEEDS = 3
ALL_RANGES = ("short_term", "medium_term", "long_term")  # about 4 weeks, 6 months and a year


@dataclass
class Seed:
    name: str
    weight: float


def _sorted(weights: dict[str, float]) -> list[Seed]:
    return [Seed(name, weight) for name, weight in sorted(weights.items(), key=lambda item: item[1], reverse=True)]


def _add_track_artists(weights: dict[str, float], tracks: list[dict]) -> None:
    for track in tracks:
        for artist in track.get("artists", []):
            weights[artist["name"]] = weights.get(artist["name"], 0) + 1


def for_you(access_token: str, time_ranges: tuple[str, ...] = ("medium_term", "short_term")) -> list[Seed]:
    """Top artists (recent and longer-term), with fallbacks for users Spotify knows little about."""
    weights: dict[str, float] = {}
    for time_range in time_ranges:
        for rank, artist in enumerate(get_top_artists(access_token, time_range=time_range, limit=20)):
            weights[artist["name"]] = weights.get(artist["name"], 0) + 1 / (rank + 1)

    fallbacks = (
        lambda: get_recently_played_tracks(access_token),
        lambda: get_saved_tracks(access_token, limit=50),
        lambda: _first_playlist_tracks(access_token),
    )
    for fetch_tracks in fallbacks:
        if len(weights) >= MIN_SEEDS:
            break
        try:
            _add_track_artists(weights, fetch_tracks())
        except httpx.HTTPStatusError as error:
            logger.info("Seed fallback skipped: %s", error)
    return _sorted(weights)


def _first_playlist_tracks(access_token: str) -> list[dict]:
    for playlist in get_my_playlists(access_token)[:3]:
        try:
            tracks = get_playlist_tracks(access_token, playlist["id"])
        except httpx.HTTPStatusError:
            continue
        if tracks:
            return tracks
    return []


def from_tracks(tracks: list[dict]) -> list[Seed]:
    weights: dict[str, float] = {}
    _add_track_artists(weights, tracks)
    return _sorted(weights)


def blend(primary: list[Seed], secondary: list[Seed], primary_share: float = 0.7) -> list[Seed]:
    """Combine two seed lists, giving the primary list primary_share of the total weight."""
    weights: dict[str, float] = {}
    for seeds, share in ((primary, primary_share), (secondary, 1 - primary_share)):
        total = sum(seed.weight for seed in seeds)
        for seed in seeds:
            weights[seed.name] = weights.get(seed.name, 0) + share * seed.weight / total
    return _sorted(weights)
