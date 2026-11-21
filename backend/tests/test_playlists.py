from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models import User, UserSong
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


@patch("app.routers.playlists.add_items_to_playlist")
def test_adding_to_playlist_records_added_feedback(mock_add_items, logged_in_client, test_db_session):
    logged_in_client.post("/playlists/p1/items", json={"uri": "spotify:track:t1"})

    row = test_db_session.query(UserSong).filter_by(spotify_id="t1").one()
    assert row.feedback == "added"
    assert row.playlist_id == "p1"


@patch("app.routers.playlists.find_track")
@patch("app.routers.playlists.add_items_to_playlist")
def test_add_item_finds_the_spotify_song_when_only_title_and_artist_are_known(mock_add_items, mock_find, logged_in_client, test_db_session):
    mock_find.return_value = {"id": "sp1", "uri": "spotify:track:sp1"}

    response = logged_in_client.post(
        "/playlists/p1/items", json={"track_id": "dz:99", "title": "Indigo", "artist": "Sam Barber"}
    )

    assert response.status_code == 201
    mock_find.assert_called_once_with("abc", "Indigo", "Sam Barber")
    mock_add_items.assert_called_once_with("abc", "p1", ["spotify:track:sp1"])
    assert test_db_session.query(UserSong).filter_by(spotify_id="dz:99").one().feedback == "added"


@patch("app.routers.playlists.find_track", return_value=None)
@patch("app.routers.playlists.add_items_to_playlist")
def test_add_item_reports_songs_not_on_spotify(mock_add_items, mock_find, logged_in_client):
    response = logged_in_client.post("/playlists/p1/items", json={"track_id": "dz:99", "title": "Indigo", "artist": "Sam Barber"})

    assert response.status_code == 404
    assert response.json()["detail"] == "not_on_spotify"
    mock_add_items.assert_not_called()


@patch("app.routers.playlists.find_track")
def test_add_item_reports_spotify_busy(mock_find, logged_in_client):
    request = httpx.Request("GET", "https://api.spotify.com/v1/search")
    mock_find.side_effect = httpx.HTTPStatusError("busy", request=request, response=httpx.Response(429, request=request))

    response = logged_in_client.post("/playlists/p1/items", json={"track_id": "dz:99", "title": "Indigo", "artist": "Sam Barber"})

    assert response.status_code == 503
    assert response.json()["detail"] == "spotify_busy"
