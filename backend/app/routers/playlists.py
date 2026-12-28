from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, StringConstraints
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.db import get_db
from app.dependencies import call_with_fresh_token, get_current_user, get_spotify_user
from app.engine.feed import record_feedback
from app.models import LibrarySong, User
from app.spotify.client import add_items_to_playlist, create_playlist, find_track, get_my_playlists, get_playlist

router = APIRouter(prefix="/playlists", tags=["playlists"])


class NewPlaylist(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class NewItem(BaseModel):
    """A song to add: its Spotify URI, or (for feed songs without a known Spotify ID) its title and artist."""

    uri: str | None = None
    track_id: str | None = None
    title: str | None = None
    artist: str | None = None


def _summary(playlist: dict) -> dict:
    return {
        "id": playlist["id"],
        "name": playlist["name"],
        "image_url": playlist["images"][0]["url"] if playlist.get("images") else None,
        "track_count": (playlist.get("items") or {}).get("total", 0),
    }


def _write_to_spotify(user: User, db: Session, spotify_call, *args):
    try:
        return call_with_fresh_token(user, db, spotify_call, *args)
    except httpx.HTTPStatusError as error:
        if error.response.status_code == 403:
            raise HTTPException(status_code=403, detail="reconnect") from error
        if error.response.status_code == 429:
            raise HTTPException(status_code=503, detail="spotify_busy") from error
        raise


@router.get("")
def list_playlists(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[dict]:
    if user.is_guest:
        counts = db.query(LibrarySong.source, func.count()).filter_by(user_id=user.id).group_by(LibrarySong.source).all()
        return [{**_summary(call_with_fresh_token(user, db, get_playlist, playlist_id)), "track_count": songs} for playlist_id, songs in counts]
    playlists = call_with_fresh_token(user, db, get_my_playlists)
    return [_summary(playlist) for playlist in playlists if playlist["owner"]["id"] == user.spotify_user_id]


@router.post("", status_code=201)
def new_playlist(body: NewPlaylist, user: User = Depends(get_spotify_user), db: Session = Depends(get_db)) -> dict:
    return _summary(_write_to_spotify(user, db, create_playlist, body.name))


@router.post("/{playlist_id}/items", status_code=201)
def add_item(
    playlist_id: str, body: NewItem, user: User = Depends(get_spotify_user), db: Session = Depends(get_db)
) -> dict:
    uri = body.uri
    if not uri:
        if not (body.title and body.artist):
            raise HTTPException(status_code=422, detail="uri, or title and artist, are required")
        # One Spotify search, only because the user chose this song.
        track = _write_to_spotify(user, db, find_track, body.title, body.artist)
        if track is None:
            raise HTTPException(status_code=404, detail="not_on_spotify")
        uri = track["uri"]
    _write_to_spotify(user, db, add_items_to_playlist, playlist_id, [uri])
    record_feedback(db, user.id, body.track_id or uri.rsplit(":", 1)[-1], "added", playlist_id)
    return {"status": "added"}
