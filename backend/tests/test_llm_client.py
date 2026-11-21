from unittest.mock import MagicMock, patch

import pytest
from google.genai import errors

from app.llm.client import MODEL_FALLBACK_CHAIN, VibeReading, read_vibe

READING = VibeReading(artists=["Diljit Dosanjh"], energy=0.8, valence=0.8, danceability=0.85, acousticness=0.1, tempo=120)


def _client_returning(mock_client_class, *results):
    mock_client = MagicMock()
    mock_client_class.return_value = mock_client
    responses = []
    for result in results:
        if isinstance(result, Exception):
            responses.append(result)
        else:
            response = MagicMock()
            response.parsed = result
            responses.append(response)
    mock_client.models.generate_content.side_effect = responses
    return mock_client


@patch("app.llm.client.genai.Client")
def test_read_vibe_parses_reading(mock_client_class):
    mock_client = _client_returning(mock_client_class, READING)

    assert read_vibe("Punjabi wedding") == READING
    call = mock_client.models.generate_content.call_args.kwargs
    assert call["model"] == MODEL_FALLBACK_CHAIN[0]
    assert "Punjabi wedding" in call["contents"]
    assert call["config"].response_schema is VibeReading


@patch("app.llm.client.genai.Client")
def test_read_vibe_uses_timeout_and_retries(mock_client_class):
    _client_returning(mock_client_class, READING)

    read_vibe("late night drive")

    http_options = mock_client_class.call_args.kwargs["http_options"]
    assert http_options.timeout == 12_000
    assert {429, 500, 503, 504} <= set(http_options.retry_options.http_status_codes)


@patch("app.llm.client.genai.Client")
def test_read_vibe_falls_back_through_models(mock_client_class):
    overloaded = errors.ServerError(503, {"error": {"code": 503, "message": "busy", "status": "UNAVAILABLE"}})
    mock_client = _client_returning(mock_client_class, overloaded, READING)

    assert read_vibe("rainy day") == READING
    models = [call.kwargs["model"] for call in mock_client.models.generate_content.call_args_list]
    assert models == list(MODEL_FALLBACK_CHAIN[:2])


@patch("app.llm.client.genai.Client")
def test_read_vibe_raises_when_every_model_fails(mock_client_class):
    missing = errors.ClientError(404, {"error": {"code": 404, "message": "nope", "status": "NOT_FOUND"}})
    _client_returning(mock_client_class, *([missing] * len(MODEL_FALLBACK_CHAIN)))

    with pytest.raises(errors.APIError):
        read_vibe("rainy day")


@patch("app.llm.client.genai.Client")
def test_read_vibe_moves_on_when_a_model_returns_unparseable_json(mock_client_class):
    mock_client = _client_returning(mock_client_class, None, READING)

    assert read_vibe("rainy day") == READING
    assert mock_client.models.generate_content.call_count == 2
