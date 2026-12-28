from typing import Literal

import httpx

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.dependencies import get_current_user
from app.engine.feed import FeedParams, mark_seen, next_tracks, record_feedback
from app.models import User

router = APIRouter(tags=["feed"])


class Feedback(BaseModel):
    track_id: str
    action: Literal["added", "rejected"]
    playlist_id: str | None = None


class Seen(BaseModel):
    track_ids: list[str] = Field(max_length=100)


@router.get("/feed")
def get_feed(
    tab: Literal["for_you", "playlist", "vibe"],
    discovery: Literal["familiar", "mix", "hidden"] = "mix",
    source: Literal["both", "new", "known"] = "both",
    period: Literal["6m", "year", "all"] = "year",
    playlist_id: str | None = None,
    vibe: str | None = Query(default=None, max_length=200),
    mood: Literal["chill", "happy", "melancholic", "aggressive", "romantic", "energetic"] | None = None,
    energy: Literal["low", "medium", "high"] | None = None,
    activity: Literal["workout", "study", "relax", "party", "commute"] | None = None,
    limit: int = Query(default=10, ge=1, le=20),
    restart: bool = False,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    if tab == "playlist" and not playlist_id:
        raise HTTPException(status_code=422, detail="playlist_id is required for the playlist tab")
    params = FeedParams(
        tab=tab,
        discovery=discovery,
        source=source,
        # A guest's playlists may be old, and there is nothing newer to go on.
        period=("all" if user.is_guest else period) if tab == "for_you" else "year",
        playlist_id=playlist_id if tab == "playlist" else None,
        vibe=((vibe or "").strip() or None) if tab == "vibe" else None,
        mood=mood if tab == "vibe" else None,
        energy=energy if tab == "vibe" else None,
        activity=activity if tab == "vibe" else None,
    )
    try:
        result = next_tracks(user, db, params, limit, restart=restart)
    except httpx.HTTPStatusError as error:
        if error.response.status_code != 429:
            raise
        # Spotify is rate-limiting the app. Say so (never "no more songs"), and pass on how long to wait.
        retry_after = error.response.headers.get("Retry-After")
        raise HTTPException(
            status_code=503, detail="spotify_busy", headers={"Retry-After": retry_after} if retry_after else None
        ) from error
    return {"tracks": result.tracks, "notice": result.notice, "exhausted": result.exhausted, "no_seeds": result.no_seeds}


@router.post("/feed/seen", status_code=204)
def post_seen(body: Seen, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> Response:
    mark_seen(db, user.id, body.track_ids)
    return Response(status_code=204)


@router.post("/feedback", status_code=204)
def post_feedback(body: Feedback, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> Response:
    record_feedback(db, user.id, body.track_id, body.action, body.playlist_id)
    return Response(status_code=204)
