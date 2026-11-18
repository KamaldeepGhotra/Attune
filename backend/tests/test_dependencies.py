from unittest.mock import MagicMock, patch

import httpx
import pytest
from fastapi import HTTPException

from app.dependencies import call_with_fresh_token
from app.models import User


def _spotify_error(status_code):
    request = httpx.Request("GET", "https://api.spotify.com/v1/me")
    return httpx.HTTPStatusError("error", request=request, response=httpx.Response(status_code, request=request))


@pytest.fixture()
def user(test_db_session):
    user = User(spotify_user_id="spotify_abc123", access_token="old-access", refresh_token="old-refresh")
    test_db_session.add(user)
    test_db_session.commit()
    return user


@patch("app.dependencies.refresh_access_token")
def test_returns_result_without_refreshing_when_token_is_valid(mock_refresh, user, test_db_session):
    spotify_call = MagicMock(return_value={"id": "spotify_abc123"})

    result = call_with_fresh_token(user, test_db_session, spotify_call, "extra-arg", limit=2)

    assert result == {"id": "spotify_abc123"}
    spotify_call.assert_called_once_with("old-access", "extra-arg", limit=2)
    mock_refresh.assert_not_called()


@patch("app.dependencies.refresh_access_token")
def test_refreshes_saves_and_retries_when_token_has_expired(mock_refresh, user, test_db_session):
    mock_refresh.return_value = {"access_token": "new-access", "refresh_token": "new-refresh"}
    spotify_call = MagicMock(side_effect=[_spotify_error(401), {"id": "spotify_abc123"}])

    result = call_with_fresh_token(user, test_db_session, spotify_call)

    assert result == {"id": "spotify_abc123"}
    mock_refresh.assert_called_once_with("old-refresh")
    assert spotify_call.call_args_list[1].args == ("new-access",)
    saved = test_db_session.query(User).filter_by(spotify_user_id="spotify_abc123").one()
    assert saved.access_token == "new-access"
    assert saved.refresh_token == "new-refresh"


@patch("app.dependencies.refresh_access_token")
def test_keeps_existing_refresh_token_when_spotify_does_not_send_a_new_one(mock_refresh, user, test_db_session):
    mock_refresh.return_value = {"access_token": "new-access"}
    spotify_call = MagicMock(side_effect=[_spotify_error(401), {}])

    call_with_fresh_token(user, test_db_session, spotify_call)

    assert user.refresh_token == "old-refresh"


@patch("app.dependencies.refresh_access_token")
def test_raises_401_when_the_refresh_itself_fails(mock_refresh, user, test_db_session):
    mock_refresh.side_effect = _spotify_error(400)
    spotify_call = MagicMock(side_effect=_spotify_error(401))

    with pytest.raises(HTTPException) as error:
        call_with_fresh_token(user, test_db_session, spotify_call)

    assert error.value.status_code == 401


@patch("app.dependencies.refresh_access_token")
def test_non_401_spotify_errors_propagate_without_refreshing(mock_refresh, user, test_db_session):
    spotify_call = MagicMock(side_effect=_spotify_error(500))

    with pytest.raises(httpx.HTTPStatusError):
        call_with_fresh_token(user, test_db_session, spotify_call)

    mock_refresh.assert_not_called()
