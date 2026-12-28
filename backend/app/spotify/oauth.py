import secrets
import threading
import time
from urllib.parse import urlencode

import httpx

from app.config import settings

SPOTIFY_AUTHORIZE_URL = "https://accounts.spotify.com/authorize"
SPOTIFY_TOKEN_URL = "https://accounts.spotify.com/api/token"
SCOPES = (
    "user-top-read user-library-read playlist-read-private "
    "playlist-modify-private playlist-modify-public user-read-recently-played"
)


_app_token_lock = threading.Lock()
_app_token: tuple[float, str] | None = None  # (when to replace it, token)


def build_authorize_url(state: str | None = None) -> str:
    state = state or secrets.token_urlsafe(16)
    params = {
        "client_id": settings.spotify_client_id,
        "response_type": "code",
        "redirect_uri": settings.spotify_redirect_uri,
        "scope": SCOPES,
        "state": state,
    }
    return f"{SPOTIFY_AUTHORIZE_URL}?{urlencode(params)}"


def exchange_code_for_tokens(code: str) -> dict:
    response = httpx.post(
        SPOTIFY_TOKEN_URL,
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": settings.spotify_redirect_uri,
        },
        auth=(settings.spotify_client_id, settings.spotify_client_secret),
    )
    response.raise_for_status()
    return response.json()


def refresh_access_token(refresh_token: str) -> dict:
    response = httpx.post(
        SPOTIFY_TOKEN_URL,
        data={"grant_type": "refresh_token", "refresh_token": refresh_token},
        auth=(settings.spotify_client_id, settings.spotify_client_secret),
    )
    response.raise_for_status()
    return response.json()


def app_token(rejected: str | None = None) -> str:
    """A token for the app itself, which can read public playlists but nobody's account. Pass a token Spotify
    turned down to get a new one."""
    global _app_token
    with _app_token_lock:
        if _app_token is None or _app_token[0] <= time.monotonic() or _app_token[1] == rejected:
            response = httpx.post(
                SPOTIFY_TOKEN_URL,
                data={"grant_type": "client_credentials"},
                auth=(settings.spotify_client_id, settings.spotify_client_secret),
            )
            response.raise_for_status()
            tokens = response.json()
            _app_token = (time.monotonic() + tokens["expires_in"] - 60, tokens["access_token"])
        return _app_token[1]
