from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.dependencies import call_with_fresh_token, get_current_user
from app.models import User
from app.spotify.client import get_my_playlists

router = APIRouter(prefix="/playlists", tags=["playlists"])


@router.get("")
def list_playlists(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[dict]:
    playlists = call_with_fresh_token(user, db, get_my_playlists)
    return [
        {
            "id": playlist["id"],
            "name": playlist["name"],
            "image_url": playlist["images"][0]["url"] if playlist.get("images") else None,
            "track_count": playlist["items"]["total"],
        }
        for playlist in playlists
        if playlist["owner"]["id"] == user.spotify_user_id
    ]
