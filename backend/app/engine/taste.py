"""How much a song sounds like the songs a user keeps: the mean distance to its nearest library songs."""

import heapq
import math
from dataclasses import dataclass, field

TASTE_KEYS = ("energy", "valence", "danceability", "acousticness", "tempo", "speechiness", "instrumentalness")
TEMPO_RANGE = 200.0
NEIGHBOURS = 10


@dataclass(frozen=True)
class ReferenceSong:
    name: str
    artist: str
    vector: dict = field(hash=False)
    spotify_id: str = ""


def vector(features: dict | None) -> dict | None:
    """The song's sound on 0-1 scales (tempo divided by 200, capped at 1). Unknown values are left out."""
    if not features:
        return None
    values = {
        key: min(features[key] / TEMPO_RANGE, 1.0) if key == "tempo" else features[key]
        for key in TASTE_KEYS
        if features.get(key) is not None
    }
    return values or None


def distance(a: dict, b: dict) -> float | None:
    """0 for the same sound, up to 1 for opposites, over the qualities both songs have."""
    shared = [key for key in a if key in b]
    if not shared:
        return None
    return math.sqrt(sum((a[key] - b[key]) ** 2 for key in shared) / len(shared))


def score(features: dict | None, reference: list[ReferenceSong], k: int = NEIGHBOURS) -> tuple[float, ReferenceSong] | None:
    """(1 - mean distance to the k nearest reference songs, the nearest one), or None if it can't be compared."""
    candidate = vector(features)
    if candidate is None:
        return None
    distances = [(d, song) for song in reference if (d := distance(candidate, song.vector)) is not None]
    if not distances:
        return None
    nearest = heapq.nsmallest(k, distances, key=lambda pair: pair[0])
    return 1 - sum(d for d, _ in nearest) / len(nearest), nearest[0][1]
