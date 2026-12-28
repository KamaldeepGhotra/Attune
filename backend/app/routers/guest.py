import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import guests, limits
from app.config import settings
from app.db import get_db
from app.sessions import SESSION_COOKIE_NAME, create_session_token

router = APIRouter(prefix="/guest", tags=["guest"])


class Playlists(BaseModel):
    links: str = Field(max_length=2000)


def _address(request: Request) -> str:
    # Hosted, every request comes from the host's proxy, which passes the visitor's address on.
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip() if settings.hosted else ""
    return forwarded or (request.client.host if request.client else "")


@router.post("", status_code=201)
def start_as_guest(body: Playlists, request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    """Use Attune from links to public Spotify playlists, without logging in to Spotify."""
    ids = guests.playlist_ids(body.links)
    if not ids or len(ids) > guests.MAX_PLAYLISTS:
        raise HTTPException(status_code=422, detail="no_playlist_link" if not ids else "too_many_playlists")
    if not limits.NEW_GUESTS_PER_ADDRESS.allow(_address(request)) or not limits.NEW_GUESTS.allow():
        raise HTTPException(status_code=429, detail="too_many_guests")
    guests.delete_old(db)
    try:
        guest = guests.create(db, ids)
    except httpx.HTTPStatusError as error:
        if error.response.status_code in (400, 403, 404):
            raise HTTPException(status_code=404, detail="playlist_not_readable") from error
        raise
    if guest is None:
        raise HTTPException(status_code=404, detail="playlist_not_readable")
    response.set_cookie(
        SESSION_COOKIE_NAME,
        create_session_token(guest.spotify_user_id),
        max_age=int(guests.KEEP_FOR.total_seconds()),
        httponly=True,
        samesite="lax",
        secure=settings.hosted,
    )
    return {"status": "started"}
