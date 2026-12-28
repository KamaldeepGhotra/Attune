import logging
import secrets

import httpx
from fastapi import APIRouter, Cookie, Depends, Response
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app import guests
from app.config import settings
from app.db import get_db
from app.engine import library
from app.models import GUEST_PREFIX, User
from app.sessions import SESSION_COOKIE_NAME, create_session_token, read_session_token
from app.spotify.client import get_current_user_profile
from app.spotify.oauth import build_authorize_url, exchange_code_for_tokens

logger = logging.getLogger(__name__)

STATE_COOKIE_NAME = "attune_oauth_state"
STATE_MAX_AGE = 600
SESSION_MAX_AGE = 30 * 24 * 3600

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/login")
def login() -> RedirectResponse:
    # Kept in a cookie so the callback can tell this browser really started the login.
    state = secrets.token_urlsafe(16)
    response = RedirectResponse(build_authorize_url(state))
    response.set_cookie(
        STATE_COOKIE_NAME, state, max_age=STATE_MAX_AGE, httponly=True, samesite="lax", secure=settings.hosted
    )
    return response


def _login_failed() -> RedirectResponse:
    response = RedirectResponse(f"{settings.frontend_url}/?login=failed")
    response.delete_cookie(STATE_COOKIE_NAME)
    return response


@router.get("/callback")
def callback(
    code: str | None = None,
    state: str | None = None,
    expected_state: str | None = Cookie(default=None, alias=STATE_COOKIE_NAME),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    # No code: the user pressed Cancel at Spotify.
    if not code or not state or not expected_state or not secrets.compare_digest(state.encode(), expected_state.encode()):
        return _login_failed()
    try:
        tokens = exchange_code_for_tokens(code)
        profile = get_current_user_profile(tokens["access_token"])
    except httpx.HTTPError:
        logger.warning("Spotify login failed", exc_info=True)
        return _login_failed()

    user = db.query(User).filter_by(spotify_user_id=profile["id"]).one_or_none()
    if user is None:
        user = User(
            spotify_user_id=profile["id"],
            access_token=tokens["access_token"],
            refresh_token=tokens.get("refresh_token", ""),
        )
        db.add(user)
    else:
        user.access_token = tokens["access_token"]
        user.refresh_token = tokens.get("refresh_token", user.refresh_token)
    db.commit()
    library.start_if_stale(db, user.id)  # in the background; the first feed page never waits for it

    redirect_response = RedirectResponse(settings.frontend_url)
    session_token = create_session_token(profile["id"])
    redirect_response.set_cookie(
        SESSION_COOKIE_NAME, session_token, max_age=SESSION_MAX_AGE, httponly=True, samesite="lax", secure=settings.hosted
    )
    redirect_response.delete_cookie(STATE_COOKIE_NAME)
    return redirect_response


@router.post("/logout")
def logout(
    response: Response,
    db: Session = Depends(get_db),
    session: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
) -> dict:
    user_id = read_session_token(session) if session else None
    if user_id and user_id.startswith(GUEST_PREFIX) and (guest := db.query(User).filter_by(spotify_user_id=user_id).one_or_none()):
        guests.delete(db, guest)
    response.delete_cookie(SESSION_COOKIE_NAME, httponly=True)
    return {"status": "logged_out"}
