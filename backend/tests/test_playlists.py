from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models import User
from app.sessions import create_session_token


@pytest.fixture()
def logged_in_client(test_db_session):
    test_db_session.add(User(spotify_user_id="spotify_abc123", access_token="abc", refresh_token="xyz"))
    test_db_session.commit()

    client = TestClient(app)
    client.cookies.set("attune_session", create_session_token("spotify_abc123"))
    return client


def test_playlists_requires_session_cookie():
    response = TestClient(app).get("/playlists")

    assert response.status_code == 401


@patch("app.routers.playlists.get_my_playlists")
def test_playlists_returns_only_playlists_the_user_owns(mock_get_my_playlists, logged_in_client):
    mock_get_my_playlists.return_value = [
        {
            "id": "p1",
            "name": "Gym",
            "owner": {"id": "spotify_abc123"},
            "images": [{"url": "https://example.com/gym.jpg"}],
            "items": {"total": 4},
        },
        {"id": "p2", "name": "Someone Else's Mix", "owner": {"id": "other_user"}, "images": [], "items": {"total": 50}},
        {"id": "p3", "name": "No Cover", "owner": {"id": "spotify_abc123"}, "images": None, "items": {"total": 0}},
    ]

    response = logged_in_client.get("/playlists")

    assert response.status_code == 200
    assert response.json() == [
        {"id": "p1", "name": "Gym", "image_url": "https://example.com/gym.jpg", "track_count": 4},
        {"id": "p3", "name": "No Cover", "image_url": None, "track_count": 0},
    ]
    mock_get_my_playlists.assert_called_once_with("abc")


def _spotify_error(status_code: int) -> httpx.HTTPStatusError:
    request = httpx.Request("POST", "https://api.spotify.com/v1/playlists/p1/items")
    return httpx.HTTPStatusError("error", request=request, response=httpx.Response(status_code, request=request))


@patch("app.routers.playlists.create_playlist")
def test_create_playlist_returns_summary(mock_create_playlist, logged_in_client):
    mock_create_playlist.return_value = {"id": "new", "name": "Late Night", "images": [], "items": {"total": 0}}

    response = logged_in_client.post("/playlists", json={"name": "Late Night"})

    assert response.status_code == 201
    assert response.json() == {"id": "new", "name": "Late Night", "image_url": None, "track_count": 0}
    mock_create_playlist.assert_called_once_with("abc", "Late Night")


@patch("app.routers.playlists.create_playlist")
def test_create_playlist_rejects_blank_name(mock_create_playlist, logged_in_client):
    response = logged_in_client.post("/playlists", json={"name": "   "})

    assert response.status_code == 422
    mock_create_playlist.assert_not_called()


@patch("app.routers.playlists.add_items_to_playlist")
def test_add_item_adds_song_to_playlist(mock_add_items, logged_in_client):
    response = logged_in_client.post("/playlists/p1/items", json={"uri": "spotify:track:1"})

    assert response.status_code == 201
    assert response.json() == {"status": "added"}
    mock_add_items.assert_called_once_with("abc", "p1", ["spotify:track:1"])


@patch("app.routers.playlists.add_items_to_playlist")
def test_add_item_returns_reconnect_when_spotify_forbids(mock_add_items, logged_in_client):
    mock_add_items.side_effect = _spotify_error(403)

    response = logged_in_client.post("/playlists/p1/items", json={"uri": "spotify:track:1"})

    assert response.status_code == 403
    assert response.json()["detail"] == "reconnect"


@patch("app.routers.playlists.create_playlist")
def test_create_playlist_returns_reconnect_when_spotify_forbids(mock_create_playlist, logged_in_client):
    mock_create_playlist.side_effect = _spotify_error(403)

    response = logged_in_client.post("/playlists", json={"name": "Late Night"})

    assert response.status_code == 403
    assert response.json()["detail"] == "reconnect"
