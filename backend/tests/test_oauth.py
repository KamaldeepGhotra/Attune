from urllib.parse import parse_qs, urlparse

import httpx
import respx

from app.config import settings
from app.spotify.oauth import build_authorize_url, exchange_code_for_tokens, refresh_access_token


def test_build_authorize_url_contains_client_id_and_state():
    url = build_authorize_url(state="teststate")

    assert settings.spotify_client_id in url
    assert "state=teststate" in url
    assert "redirect_uri=" in url


def test_build_authorize_url_requests_playlist_write_and_recently_played_scopes():
    scope = parse_qs(urlparse(build_authorize_url(state="s")).query)["scope"][0]

    assert scope == (
        "user-top-read user-library-read playlist-read-private "
        "playlist-modify-private playlist-modify-public user-read-recently-played"
    )


@respx.mock
def test_exchange_code_for_tokens_returns_token_payload():
    respx.post("https://accounts.spotify.com/api/token").mock(
        return_value=httpx.Response(200, json={"access_token": "abc", "refresh_token": "xyz"})
    )

    tokens = exchange_code_for_tokens("some-code")

    assert tokens["access_token"] == "abc"
    assert tokens["refresh_token"] == "xyz"


@respx.mock
def test_refresh_access_token_sends_refresh_grant_and_returns_new_token():
    route = respx.post("https://accounts.spotify.com/api/token").mock(
        return_value=httpx.Response(200, json={"access_token": "new-access"})
    )

    tokens = refresh_access_token("old-refresh")

    assert tokens["access_token"] == "new-access"
    body = route.calls.last.request.content.decode()
    assert "grant_type=refresh_token" in body
    assert "refresh_token=old-refresh" in body
