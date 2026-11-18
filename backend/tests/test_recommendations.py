from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient

from app.llm.client import ArtistSuggestion
from app.main import app
from app.models import User
from app.sessions import create_session_token

KNOWN_TRACK = {"id": "known1", "name": "Known Song", "artists": [{"name": "Known Artist"}]}


def _track(track_id, artist_name):
    return {"id": track_id, "name": f"Song {track_id}", "artists": [{"name": artist_name}]}


@pytest.fixture()
def logged_in_client(test_db_session):
    user = User(spotify_user_id="spotify_abc123", access_token="abc", refresh_token="xyz")
    test_db_session.add(user)
    test_db_session.commit()

    client = TestClient(app)
    client.cookies.set("attune_session", create_session_token("spotify_abc123"))
    return client


def test_recommendations_requires_session_cookie():
    client = TestClient(app)

    response = client.get("/recommendations")

    assert response.status_code == 401


@patch("app.dependencies.refresh_access_token")
@patch("app.routers.recommendations.get_top_tracks")
def test_recommendations_returns_401_when_the_token_cannot_be_refreshed(
    mock_get_top_tracks, mock_refresh, logged_in_client
):
    request = httpx.Request("GET", "https://api.spotify.com/v1/me/top/tracks")
    mock_get_top_tracks.side_effect = httpx.HTTPStatusError(
        "expired", request=request, response=httpx.Response(401, request=request)
    )
    refresh_request = httpx.Request("POST", "https://accounts.spotify.com/api/token")
    mock_refresh.side_effect = httpx.HTTPStatusError(
        "invalid_grant", request=refresh_request, response=httpx.Response(400, request=refresh_request)
    )

    response = logged_in_client.get("/recommendations")

    assert response.status_code == 401


@patch("app.routers.recommendations.search_tracks")
@patch("app.routers.recommendations.suggest_artists")
@patch("app.routers.recommendations.get_top_tracks")
def test_recommendations_returns_new_tracks_with_reasons(
    mock_get_top_tracks, mock_suggest_artists, mock_search_tracks, logged_in_client
):
    mock_get_top_tracks.return_value = [KNOWN_TRACK]
    mock_suggest_artists.return_value = [ArtistSuggestion(artist="New Artist", reason="Like Known Artist")]
    mock_search_tracks.return_value = [KNOWN_TRACK, _track("new1", "New Artist")]

    response = logged_in_client.get("/recommendations")

    assert response.status_code == 200
    body = response.json()
    assert body["source"] == "discovery"
    assert [track["id"] for track in body["tracks"]] == ["new1"]
    assert body["tracks"][0]["reason"] == "Like Known Artist"
    mock_suggest_artists.assert_called_once_with([KNOWN_TRACK], vibe=None)
    mock_search_tracks.assert_called_once_with("abc", 'artist:"New Artist"', limit=3)


@patch("app.routers.recommendations.search_tracks")
@patch("app.routers.recommendations.suggest_artists")
@patch("app.routers.recommendations.get_top_tracks")
def test_recommendations_excludes_tracks_by_artists_the_user_already_listens_to(
    mock_get_top_tracks, mock_suggest_artists, mock_search_tracks, logged_in_client
):
    mock_get_top_tracks.return_value = [KNOWN_TRACK]
    mock_suggest_artists.return_value = [ArtistSuggestion(artist="New Artist", reason="r")]
    mock_search_tracks.return_value = [_track("other1", "known artist"), _track("new1", "New Artist")]

    response = logged_in_client.get("/recommendations")

    assert [track["id"] for track in response.json()["tracks"]] == ["new1"]


@patch("app.routers.recommendations.search_tracks")
@patch("app.routers.recommendations.suggest_artists")
@patch("app.routers.recommendations.get_top_tracks")
def test_recommendations_dedupes_tracks_found_by_multiple_suggestions(
    mock_get_top_tracks, mock_suggest_artists, mock_search_tracks, logged_in_client
):
    mock_get_top_tracks.return_value = [KNOWN_TRACK]
    mock_suggest_artists.return_value = [
        ArtistSuggestion(artist="Artist One", reason="r1"),
        ArtistSuggestion(artist="Artist Two", reason="r2"),
    ]
    shared = _track("shared1", "Artist One")
    mock_search_tracks.side_effect = [[shared], [shared]]

    response = logged_in_client.get("/recommendations")

    assert [track["id"] for track in response.json()["tracks"]] == ["shared1"]


@patch("app.routers.recommendations.search_tracks")
@patch("app.routers.recommendations.suggest_artists")
@patch("app.routers.recommendations.get_top_tracks")
def test_recommendations_skips_failed_search_and_keeps_others(
    mock_get_top_tracks, mock_suggest_artists, mock_search_tracks, logged_in_client
):
    mock_get_top_tracks.return_value = [KNOWN_TRACK]
    mock_suggest_artists.return_value = [
        ArtistSuggestion(artist="Artist One", reason="r1"),
        ArtistSuggestion(artist="Artist Two", reason="r2"),
    ]
    failing_request = httpx.Request("GET", "https://api.spotify.com/v1/search")
    mock_search_tracks.side_effect = [
        httpx.HTTPStatusError("rate limited", request=failing_request, response=httpx.Response(429, request=failing_request)),
        [_track("new1", "Artist Two")],
    ]

    response = logged_in_client.get("/recommendations")

    assert response.status_code == 200
    assert [track["id"] for track in response.json()["tracks"]] == ["new1"]


@patch("app.routers.recommendations.search_tracks")
@patch("app.routers.recommendations.suggest_artists")
@patch("app.routers.recommendations.get_top_tracks")
def test_recommendations_falls_back_to_top_tracks_when_llm_call_fails(
    mock_get_top_tracks, mock_suggest_artists, mock_search_tracks, logged_in_client
):
    mock_get_top_tracks.return_value = [KNOWN_TRACK]
    mock_suggest_artists.side_effect = Exception("LLM API unavailable")

    response = logged_in_client.get("/recommendations")

    assert response.status_code == 200
    assert response.json() == {"source": "fallback", "tracks": [KNOWN_TRACK]}
    mock_search_tracks.assert_not_called()


@patch("app.routers.recommendations.search_tracks")
@patch("app.routers.recommendations.suggest_artists")
@patch("app.routers.recommendations.get_top_tracks")
def test_recommendations_falls_back_to_top_tracks_when_no_new_tracks_are_found(
    mock_get_top_tracks, mock_suggest_artists, mock_search_tracks, logged_in_client
):
    mock_get_top_tracks.return_value = [KNOWN_TRACK]
    mock_suggest_artists.return_value = [ArtistSuggestion(artist="Known Artist", reason="r")]
    mock_search_tracks.return_value = [KNOWN_TRACK]

    response = logged_in_client.get("/recommendations")

    assert response.json() == {"source": "fallback", "tracks": [KNOWN_TRACK]}


@patch("app.routers.recommendations.search_tracks")
@patch("app.routers.recommendations.suggest_artists")
@patch("app.routers.recommendations.get_top_tracks")
def test_recommendations_default_to_recent_listening(
    mock_get_top_tracks, mock_suggest_artists, mock_search_tracks, logged_in_client
):
    mock_get_top_tracks.return_value = [KNOWN_TRACK]
    mock_suggest_artists.return_value = []

    logged_in_client.get("/recommendations")

    mock_get_top_tracks.assert_called_once_with("abc", time_range="short_term")


@patch("app.routers.recommendations.search_tracks")
@patch("app.routers.recommendations.suggest_artists")
@patch("app.routers.recommendations.get_top_tracks")
def test_recommendations_based_on_all_time_use_long_term_listening(
    mock_get_top_tracks, mock_suggest_artists, mock_search_tracks, logged_in_client
):
    mock_get_top_tracks.return_value = [KNOWN_TRACK]
    mock_suggest_artists.return_value = []

    logged_in_client.get("/recommendations", params={"based_on": "all_time"})

    mock_get_top_tracks.assert_called_once_with("abc", time_range="long_term")


@patch("app.routers.recommendations.search_tracks")
@patch("app.routers.recommendations.suggest_artists")
@patch("app.routers.recommendations.get_playlist_tracks")
@patch("app.routers.recommendations.get_top_tracks")
def test_recommendations_based_on_a_playlist_use_its_tracks_as_the_taste(
    mock_get_top_tracks, mock_get_playlist_tracks, mock_suggest_artists, mock_search_tracks, logged_in_client
):
    mock_get_playlist_tracks.return_value = [KNOWN_TRACK]
    mock_suggest_artists.return_value = [ArtistSuggestion(artist="New Artist", reason="Fits your Gym playlist")]
    mock_search_tracks.return_value = [_track("new1", "New Artist")]

    response = logged_in_client.get("/recommendations", params={"based_on": "playlist", "playlist_id": "p1"})

    assert [track["id"] for track in response.json()["tracks"]] == ["new1"]
    mock_get_playlist_tracks.assert_called_once_with("abc", "p1")
    mock_get_top_tracks.assert_not_called()
    mock_suggest_artists.assert_called_once_with([KNOWN_TRACK], vibe=None)


def test_recommendations_based_on_a_playlist_require_a_playlist_id(logged_in_client):
    response = logged_in_client.get("/recommendations", params={"based_on": "playlist"})

    assert response.status_code == 422


@patch("app.routers.recommendations.search_tracks")
@patch("app.routers.recommendations.suggest_artists")
@patch("app.routers.recommendations.get_top_tracks")
def test_recommendations_pass_the_chosen_vibe_to_the_llm(
    mock_get_top_tracks, mock_suggest_artists, mock_search_tracks, logged_in_client
):
    mock_get_top_tracks.return_value = [KNOWN_TRACK]
    mock_suggest_artists.return_value = []

    logged_in_client.get(
        "/recommendations",
        params={"mood": "chill", "energy": "low", "activity": "study", "vibe": "rainy day coffee shop"},
    )

    vibe = mock_suggest_artists.call_args.kwargs["vibe"]
    assert "mood: chill" in vibe
    assert "energy: low" in vibe
    assert "activity: study" in vibe
    assert "rainy day coffee shop" in vibe


@pytest.mark.parametrize(
    "params",
    [
        {"based_on": "yesterday"},
        {"mood": "spicy"},
        {"energy": "extreme"},
        {"activity": "sleeping"},
        {"vibe": "x" * 201},
    ],
)
def test_recommendations_reject_invalid_taste_or_vibe_values(params, logged_in_client):
    response = logged_in_client.get("/recommendations", params=params)

    assert response.status_code == 422


@patch("app.routers.recommendations.search_tracks")
@patch("app.routers.recommendations.suggest_artists")
@patch("app.routers.recommendations.get_top_tracks")
def test_recommendations_dedupe_the_same_song_released_under_different_track_ids(
    mock_get_top_tracks, mock_suggest_artists, mock_search_tracks, logged_in_client
):
    mock_get_top_tracks.return_value = [KNOWN_TRACK]
    mock_suggest_artists.return_value = [ArtistSuggestion(artist="Burna Boy", reason="r")]
    single = {"id": "single1", "name": "wgft (feat. Burna Boy)", "artists": [{"name": "Gunna"}, {"name": "Burna Boy"}]}
    album_version = {**single, "id": "album1", "artists": [{"name": "Burna Boy"}, {"name": "Gunna"}]}
    mock_search_tracks.return_value = [single, album_version]

    response = logged_in_client.get("/recommendations")

    assert [track["id"] for track in response.json()["tracks"]] == ["single1"]
