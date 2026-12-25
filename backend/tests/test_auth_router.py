from unittest.mock import patch

from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.models import User


def test_login_redirects_to_spotify_authorize_url():
    client = TestClient(app, follow_redirects=False)

    response = client.get("/auth/login")

    assert response.status_code in (302, 307)
    assert "accounts.spotify.com/authorize" in response.headers["location"]


@patch("app.engine.library._spawn")
@patch("app.routers.auth.get_current_user_profile")
@patch("app.routers.auth.exchange_code_for_tokens")
def test_callback_creates_user_and_redirects_to_frontend(mock_exchange, mock_profile, mock_spawn, test_db_session):
    mock_exchange.return_value = {"access_token": "abc", "refresh_token": "xyz"}
    mock_profile.return_value = {"id": "spotify_abc123", "display_name": "Test User"}

    client = TestClient(app, follow_redirects=False)
    response = client.get("/auth/callback", params={"code": "some-code"})

    assert response.status_code in (302, 307)
    assert response.headers["location"] == settings.frontend_url
    assert "attune_session" in response.cookies

    user = test_db_session.query(User).filter_by(spotify_user_id="spotify_abc123").one()
    assert user.access_token == "abc"
    mock_spawn.assert_called_once_with(user.id)  # the library sync starts in the background


def test_logout_clears_the_session_cookie():
    client = TestClient(app)
    client.cookies.set("attune_session", "some-session-token")

    response = client.post("/auth/logout")

    assert response.status_code == 200
    set_cookie = response.headers["set-cookie"]
    assert "attune_session=" in set_cookie
    assert "Max-Age=0" in set_cookie
