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


def test_me_requires_session_cookie():
    response = TestClient(app).get("/me")

    assert response.status_code == 401


@patch("app.routers.me.get_current_user_profile")
def test_me_returns_display_name_and_image(mock_profile, logged_in_client):
    mock_profile.return_value = {
        "id": "spotify_abc123",
        "display_name": "Kam",
        "images": [{"url": "https://example.com/avatar.jpg"}],
    }

    response = logged_in_client.get("/me")

    assert response.status_code == 200
    assert response.json() == {"display_name": "Kam", "image_url": "https://example.com/avatar.jpg"}
    mock_profile.assert_called_once_with("abc")


@patch("app.routers.me.get_current_user_profile")
def test_me_falls_back_to_spotify_id_when_profile_has_no_name_or_image(mock_profile, logged_in_client):
    mock_profile.return_value = {"id": "spotify_abc123", "display_name": None, "images": []}

    response = logged_in_client.get("/me")

    assert response.json() == {"display_name": "spotify_abc123", "image_url": None}


def _expired_error():
    request = httpx.Request("GET", "https://api.spotify.com/v1/me")
    return httpx.HTTPStatusError("expired", request=request, response=httpx.Response(401, request=request))


@patch("app.dependencies.refresh_access_token")
@patch("app.routers.me.get_current_user_profile")
def test_me_refreshes_an_expired_token_and_succeeds(mock_profile, mock_refresh, logged_in_client):
    mock_refresh.return_value = {"access_token": "new-access"}
    mock_profile.side_effect = [_expired_error(), {"id": "spotify_abc123", "display_name": "Kam", "images": []}]

    response = logged_in_client.get("/me")

    assert response.status_code == 200
    assert response.json()["display_name"] == "Kam"
    assert mock_profile.call_args_list[1].args == ("new-access",)


@patch("app.dependencies.refresh_access_token")
@patch("app.routers.me.get_current_user_profile")
def test_me_returns_401_when_the_token_cannot_be_refreshed(mock_profile, mock_refresh, logged_in_client):
    mock_profile.side_effect = _expired_error()
    request = httpx.Request("POST", "https://accounts.spotify.com/api/token")
    mock_refresh.side_effect = httpx.HTTPStatusError(
        "invalid_grant", request=request, response=httpx.Response(400, request=request)
    )

    response = logged_in_client.get("/me")

    assert response.status_code == 401


@patch("app.dependencies.refresh_access_token")
@patch("app.routers.me.get_current_user_profile")
def test_a_spotify_outage_while_refreshing_does_not_end_the_session(mock_profile, mock_refresh, logged_in_client):
    mock_profile.side_effect = _expired_error()
    request = httpx.Request("POST", "https://accounts.spotify.com/api/token")
    mock_refresh.side_effect = httpx.HTTPStatusError("down", request=request, response=httpx.Response(503, request=request))

    assert logged_in_client.get("/me").status_code == 502


@patch("app.routers.me.get_current_user_profile")
def test_a_spotify_rate_limit_is_reported_as_busy(mock_profile, logged_in_client):
    request = httpx.Request("GET", "https://api.spotify.com/v1/me")
    mock_profile.side_effect = httpx.HTTPStatusError("busy", request=request, response=httpx.Response(429, request=request))

    response = logged_in_client.get("/me", headers={"Origin": "http://127.0.0.1:5173"})

    assert response.status_code == 503
    assert response.json() == {"detail": "spotify_busy"}
    assert "access-control-allow-origin" in response.headers  # or the browser hides the status from the app


@patch("app.routers.me.get_current_user_profile")
def test_a_spotify_timeout_is_reported_not_crashed(mock_profile, logged_in_client):
    mock_profile.side_effect = httpx.ReadTimeout("slow")

    assert logged_in_client.get("/me").status_code == 502
