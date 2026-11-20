from unittest.mock import patch

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from app.main import app
from app.models import User
from app.previews import find_preview_url
from app.sessions import create_session_token

DEEZER = "https://api.deezer.com"


@pytest.fixture()
def logged_in_client(test_db_session):
    test_db_session.add(User(spotify_user_id="spotify_abc123", access_token="abc", refresh_token="xyz"))
    test_db_session.commit()

    client = TestClient(app)
    client.cookies.set("attune_session", create_session_token("spotify_abc123"))
    return client


def _search_hit(title: str, artist: str, preview: str = "u") -> dict:
    return {"title": title, "artist": {"name": artist}, "preview": preview}


@respx.mock
def test_returns_preview_from_isrc_match():
    respx.get(f"{DEEZER}/track/isrc:USX1").mock(
        return_value=httpx.Response(200, json={"preview": "https://cdnt-preview.dzcdn.net/a.mp3"})
    )
    search = respx.get(f"{DEEZER}/search")

    assert find_preview_url("USX1", "Song", "Artist") == "https://cdnt-preview.dzcdn.net/a.mp3"
    assert not search.called


@respx.mock
def test_falls_back_to_search_when_isrc_unknown():
    respx.get(f"{DEEZER}/track/isrc:X").mock(return_value=httpx.Response(200, json={"error": {"code": 800}}))
    respx.get(f"{DEEZER}/search").mock(
        return_value=httpx.Response(200, json={"data": [_search_hit("Are You Even Real", "Teddy Swims")]})
    )

    assert find_preview_url("X", "Are You Even Real (feat. Givēon)", "Teddy Swims") == "u"


@respx.mock
def test_search_skips_covers_by_other_artists():
    respx.get(f"{DEEZER}/track/isrc:X").mock(return_value=httpx.Response(200, json={"error": {"code": 800}}))
    respx.get(f"{DEEZER}/search").mock(
        return_value=httpx.Response(200, json={"data": [_search_hit("Are You Even Real", "Sunfly House Band")]})
    )

    assert find_preview_url("X", "Are You Even Real", "Teddy Swims") is None


@respx.mock
def test_search_accepts_title_with_version_suffix():
    respx.get(f"{DEEZER}/track/isrc:X").mock(return_value=httpx.Response(200, json={"error": {"code": 800}}))
    respx.get(f"{DEEZER}/search").mock(
        return_value=httpx.Response(
            200, json={"data": [_search_hit("Stubborn Love (Live from Wrigley Field)", "THE LUMINEERS")]}
        )
    )

    assert find_preview_url("X", "Stubborn Love", "The Lumineers") == "u"


@respx.mock
def test_search_rejects_a_different_song_whose_title_starts_the_same():
    respx.get(f"{DEEZER}/track/isrc:X").mock(return_value=httpx.Response(200, json={"error": {"code": 800}}))
    respx.get(f"{DEEZER}/search").mock(
        return_value=httpx.Response(200, json={"data": [_search_hit("Lovely", "Artist")]})
    )

    assert find_preview_url("X", "Love", "Artist") is None


@respx.mock
def test_skips_isrc_lookup_when_track_has_no_isrc():
    search = respx.get(f"{DEEZER}/search").mock(
        return_value=httpx.Response(200, json={"data": [_search_hit("Song", "Artist")]})
    )

    assert find_preview_url(None, "Song", "Artist") == "u"
    assert search.called
    assert len(respx.calls) == 1


@respx.mock
def test_returns_none_when_deezer_fails():
    respx.get(f"{DEEZER}/track/isrc:X").mock(return_value=httpx.Response(500))
    respx.get(f"{DEEZER}/search").mock(side_effect=httpx.ConnectTimeout("timed out"))

    assert find_preview_url("X", "Song", "Artist") is None


def test_previews_endpoint_requires_login():
    response = TestClient(app).get("/previews", params={"title": "T", "artist": "A"})

    assert response.status_code == 401


@patch("app.routers.previews.find_preview_url")
def test_previews_endpoint_returns_url(mock_find_preview_url, logged_in_client):
    mock_find_preview_url.return_value = "u"

    response = logged_in_client.get("/previews", params={"isrc": "X", "title": "T", "artist": "A"})

    assert response.status_code == 200
    assert response.json() == {"url": "u"}
    mock_find_preview_url.assert_called_once_with("X", "T", "A")
