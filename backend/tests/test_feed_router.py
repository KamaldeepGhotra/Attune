from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.engine.feed import FeedParams, FeedResult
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


def test_feed_requires_login():
    assert TestClient(app).get("/feed", params={"tab": "for_you"}).status_code == 401


@patch("app.routers.feed.next_tracks")
def test_feed_passes_params_and_returns_result(mock_next_tracks, logged_in_client):
    mock_next_tracks.return_value = FeedResult(tracks=[{"id": "t1"}], notice="heads up", exhausted=False)

    response = logged_in_client.get("/feed", params={"tab": "vibe", "vibe": "rainy day", "mood": "chill", "discovery": "hidden", "limit": 1, "restart": True, "source": "new"})

    assert response.status_code == 200
    assert response.json() == {"tracks": [{"id": "t1"}], "notice": "heads up", "exhausted": False, "no_seeds": False}
    _, _, params, limit = mock_next_tracks.call_args.args
    assert params == FeedParams(tab="vibe", discovery="hidden", vibe="rainy day", mood="chill", source="new")
    assert limit == 1
    assert mock_next_tracks.call_args.kwargs == {"restart": True}


@patch("app.routers.feed.next_tracks")
def test_feed_playlist_tab_requires_playlist_id(mock_next_tracks, logged_in_client):
    assert logged_in_client.get("/feed", params={"tab": "playlist"}).status_code == 422
    mock_next_tracks.assert_not_called()


def test_feed_rejects_unknown_tab(logged_in_client):
    assert logged_in_client.get("/feed", params={"tab": "everything"}).status_code == 422


def test_feedback_rejected_is_recorded(logged_in_client, test_db_session):
    response = logged_in_client.post("/feedback", json={"track_id": "t1", "action": "rejected"})

    assert response.status_code == 204
    row = test_db_session.query(UserSong).filter_by(spotify_id="t1").one()
    assert row.feedback == "rejected"
    assert row.feedback_at is not None


@patch("app.routers.feed.next_tracks")
def test_spotify_rate_limit_is_reported_as_busy(mock_next_tracks, logged_in_client):
    import httpx

    request = httpx.Request("GET", "https://api.spotify.com/v1/me/top/artists")
    mock_next_tracks.side_effect = httpx.HTTPStatusError(
        "busy", request=request, response=httpx.Response(429, headers={"Retry-After": "120"}, request=request)
    )

    response = logged_in_client.get("/feed", params={"tab": "for_you"})

    assert response.status_code == 503
    assert response.json()["detail"] == "spotify_busy"
    assert response.headers["Retry-After"] == "120"


def test_seen_songs_are_recorded(logged_in_client, test_db_session):
    response = logged_in_client.post("/feed/seen", json={"track_ids": ["t1", "t2"]})

    assert response.status_code == 204
    assert {row.spotify_id for row in test_db_session.query(UserSong)} == {"t1", "t2"}


def test_seen_requires_login():
    assert TestClient(app).post("/feed/seen", json={"track_ids": ["t1"]}).status_code == 401


def test_feed_rejects_unknown_source(logged_in_client):
    assert logged_in_client.get("/feed", params={"tab": "for_you", "source": "everyone"}).status_code == 422


@patch("app.routers.feed.next_tracks", return_value=FeedResult(tracks=[]))
def test_period_only_applies_to_for_you(mock_next_tracks, logged_in_client):
    logged_in_client.get("/feed", params={"tab": "for_you", "period": "6m"})
    assert mock_next_tracks.call_args.args[2].period == "6m"

    logged_in_client.get("/feed", params={"tab": "vibe", "mood": "chill", "period": "6m"})
    assert mock_next_tracks.call_args.args[2] == FeedParams(tab="vibe", mood="chill")
