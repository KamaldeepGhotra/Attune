import logging
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.dependencies import call_with_fresh_token, get_current_user
from app.llm.client import suggest_artists
from app.models import User
from app.spotify.client import get_playlist_tracks, get_top_tracks, search_tracks

router = APIRouter(prefix="/recommendations", tags=["recommendations"])
logger = logging.getLogger(__name__)

TIME_RANGES = {"recent": "short_term", "all_time": "long_term"}


def _song_key(track: dict) -> tuple:
    # Spotify often lists one song under several track IDs (single vs. album release).
    return track["name"].lower(), tuple(sorted(artist["name"].lower() for artist in track.get("artists", [])))


def _describe_vibe(mood: str | None, energy: str | None, activity: str | None, vibe: str | None) -> str | None:
    parts = [
        f"{label}: {value}"
        for label, value in (("mood", mood), ("energy", energy), ("activity", activity))
        if value
    ]
    if vibe:
        parts.append(f'in their own words, "{vibe}"')
    return ", ".join(parts) or None


@router.get("")
def get_recommendations(
    based_on: Literal["recent", "all_time", "playlist"] = "recent",
    playlist_id: str | None = None,
    mood: Literal["chill", "happy", "melancholic", "aggressive", "romantic", "energetic"] | None = None,
    energy: Literal["low", "medium", "high"] | None = None,
    activity: Literal["workout", "study", "relax", "party", "commute"] | None = None,
    vibe: str | None = Query(default=None, max_length=200),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    if based_on == "playlist":
        if not playlist_id:
            raise HTTPException(status_code=422, detail="playlist_id is required when based_on is playlist")
        seed_tracks = call_with_fresh_token(user, db, get_playlist_tracks, playlist_id)
    else:
        seed_tracks = call_with_fresh_token(user, db, get_top_tracks, time_range=TIME_RANGES[based_on])

    try:
        suggestions = suggest_artists(seed_tracks, vibe=_describe_vibe(mood, energy, activity, vibe))
    except Exception:
        logger.warning("candidate discovery failed; falling back to the seed tracks", exc_info=True)
        suggestions = []

    known_artists = {artist["name"].lower() for track in seed_tracks for artist in track.get("artists", [])}
    seen_ids = {track["id"] for track in seed_tracks}
    seen_songs = {_song_key(track) for track in seed_tracks}
    candidates = []
    for suggestion in suggestions:
        try:
            results = search_tracks(user.access_token, f'artist:"{suggestion.artist}"', limit=3)
        except httpx.HTTPError:
            continue
        for track in results:
            if track["id"] in seen_ids or _song_key(track) in seen_songs:
                continue
            if any(artist["name"].lower() in known_artists for artist in track.get("artists", [])):
                continue
            candidates.append({**track, "reason": suggestion.reason})
            seen_ids.add(track["id"])
            seen_songs.add(_song_key(track))

    if not candidates:
        return {"source": "fallback", "tracks": seed_tracks}
    return {"source": "discovery", "tracks": candidates}
