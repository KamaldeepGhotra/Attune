from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, StringConstraints
from sqlalchemy.orm import Session

from app.db import get_db
from app.dependencies import call_with_fresh_token, get_current_user
from app.models import User
from app.spotify.client import add_items_to_playlist, create_playlist, get_my_playlists

router = APIRouter(prefix="/playlists", tags=["playlists"])


class NewPlaylist(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class NewItem(BaseModel):
    uri: str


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
        raise


@router.get("")
def list_playlists(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[dict]:
    playlists = call_with_fresh_token(user, db, get_my_playlists)
    return [_summary(playlist) for playlist in playlists if playlist["owner"]["id"] == user.spotify_user_id]


@router.post("", status_code=201)
def new_playlist(body: NewPlaylist, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    return _summary(_write_to_spotify(user, db, create_playlist, body.name))


@router.post("/{playlist_id}/items", status_code=201)
def add_item(
    playlist_id: str, body: NewItem, user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    _write_to_spotify(user, db, add_items_to_playlist, playlist_id, [body.uri])
    return {"status": "added"}
