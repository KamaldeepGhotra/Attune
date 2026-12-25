from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.config import settings
from app.main import app, check_session_secret, serve_frontend
from app.models import User


def test_tokens_are_encrypted_in_the_database(test_db_session):
    test_db_session.add(User(spotify_user_id="u1", access_token="my-access", refresh_token="my-refresh"))
    test_db_session.commit()
    test_db_session.expire_all()

    stored = test_db_session.execute(text("SELECT access_token, refresh_token FROM users")).one()
    user = test_db_session.query(User).one()

    assert "my-access" not in stored[0] and "my-refresh" not in stored[1]
    assert (user.access_token, user.refresh_token) == ("my-access", "my-refresh")


def test_tokens_saved_before_encryption_still_work(test_db_session):
    test_db_session.add(User(spotify_user_id="u1"))
    test_db_session.commit()
    test_db_session.execute(text("UPDATE users SET access_token = 'old-plain'"))
    test_db_session.commit()

    assert test_db_session.query(User).one().access_token == "old-plain"


@pytest.mark.parametrize(("frontend_url", "secure"), [("https://attune.example", True), ("http://127.0.0.1:5173", False)])
@patch("app.engine.library._spawn")
@patch("app.routers.auth.get_current_user_profile", return_value={"id": "u1"})
@patch("app.routers.auth.exchange_code_for_tokens", return_value={"access_token": "a", "refresh_token": "r"})
def test_cookies_are_https_only_when_hosted(_exchange, _profile, _spawn, frontend_url, secure, test_db_session, monkeypatch):
    monkeypatch.setattr(settings, "frontend_url", frontend_url)
    client = TestClient(app, base_url="https://testserver", follow_redirects=False)

    login = client.get("/auth/login")
    callback = client.get("/auth/callback", params={"code": "c", "state": client.cookies["attune_oauth_state"]})

    assert ("Secure" in login.headers["set-cookie"]) is secure
    session_cookie = next(c for c in callback.headers.get_list("set-cookie") if c.startswith("attune_session="))
    assert ("Secure" in session_cookie) is secure


@pytest.mark.parametrize("secret", ["", "dev-secret-change-me", "change-me-to-a-random-string"])
def test_hosted_app_refuses_a_known_session_secret(secret, monkeypatch):
    monkeypatch.setattr(settings, "session_secret", secret)

    monkeypatch.setattr(settings, "frontend_url", "http://127.0.0.1:5173")
    check_session_secret()  # fine on the developer's own machine

    monkeypatch.setattr(settings, "frontend_url", "https://attune.example")
    with pytest.raises(RuntimeError, match="SESSION_SECRET"):
        check_session_secret()


def test_built_frontend_is_served_next_to_the_api(tmp_path):
    (tmp_path / "index.html").write_text("<title>Attune</title>")
    hosted = FastAPI()
    hosted.get("/me")(lambda: {"id": "u1"})
    serve_frontend(hosted, tmp_path)
    client = TestClient(hosted)

    page = client.get("/?login=failed")

    assert "Attune" in page.text
    assert page.headers["cache-control"] == "no-cache"
    assert client.get("/me").json() == {"id": "u1"}


def test_nothing_is_served_without_a_built_frontend(tmp_path):
    local = FastAPI()
    serve_frontend(local, tmp_path / "missing")

    assert TestClient(local).get("/").status_code == 404
