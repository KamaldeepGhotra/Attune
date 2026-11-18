from unittest.mock import MagicMock, patch

import pytest
from google.genai import errors

from app.llm.client import MODEL_FALLBACK_CHAIN, ArtistSuggestion, ArtistSuggestions, suggest_artists


def _mock_client_returning(mock_client_class, suggestions):
    mock_client = MagicMock()
    mock_client_class.return_value = mock_client
    mock_response = MagicMock()
    mock_response.parsed = ArtistSuggestions(suggestions=suggestions)
    mock_client.models.generate_content.return_value = mock_response
    return mock_client


@patch("app.llm.client.genai.Client")
def test_suggest_artists_returns_parsed_suggestions(mock_client_class):
    suggestion = ArtistSuggestion(artist="Noah Kahan", reason="Folk storytelling like Zach Bryan")
    mock_client = _mock_client_returning(mock_client_class, [suggestion])

    top_tracks = [
        {"name": "Song A", "artists": [{"name": "Zach Bryan"}]},
        {"name": "Song B", "artists": [{"name": "Olivia Dean"}]},
    ]

    result = suggest_artists(top_tracks, count=1)

    assert result == [suggestion]
    call_kwargs = mock_client.models.generate_content.call_args.kwargs
    assert call_kwargs["model"] == "gemini-flash-lite-latest"
    assert "Zach Bryan" in call_kwargs["contents"]
    assert "Olivia Dean" in call_kwargs["contents"]


@patch("app.llm.client.genai.Client")
def test_suggest_artists_asks_for_artist_names_not_genres(mock_client_class):
    mock_client = _mock_client_returning(mock_client_class, [])

    suggest_artists([{"name": "Song A", "artists": [{"name": "Tame Impala"}]}])

    prompt = mock_client.models.generate_content.call_args.kwargs["contents"].lower()
    assert "not a genre" in prompt
    assert "never suggest" in prompt


@patch("app.llm.client.genai.Client")
def test_suggest_artists_includes_the_requested_vibe_in_the_prompt(mock_client_class):
    mock_client = _mock_client_returning(mock_client_class, [])

    suggest_artists([{"name": "Song A", "artists": [{"name": "Artist A"}]}], vibe="mood: chill, energy: low")

    prompt = mock_client.models.generate_content.call_args.kwargs["contents"]
    assert "mood: chill, energy: low" in prompt


@patch("app.llm.client.genai.Client")
def test_suggest_artists_omits_vibe_line_when_no_vibe_given(mock_client_class):
    mock_client = _mock_client_returning(mock_client_class, [])

    suggest_artists([{"name": "Song A", "artists": [{"name": "Artist A"}]}])

    prompt = mock_client.models.generate_content.call_args.kwargs["contents"].lower()
    assert "right now they want" not in prompt


@patch("app.llm.client.genai.Client")
def test_suggest_artists_retries_on_overload_errors_with_a_timeout(mock_client_class):
    _mock_client_returning(mock_client_class, [])

    suggest_artists([{"name": "Song A", "artists": [{"name": "Artist A"}]}])

    http_options = mock_client_class.call_args.kwargs["http_options"]
    assert http_options.timeout == 12_000
    assert http_options.retry_options.attempts == 2
    assert {429, 500, 503, 504} <= set(http_options.retry_options.http_status_codes)


@patch("app.llm.client.genai.Client")
def test_suggest_artists_falls_back_to_the_next_model_when_one_is_unavailable(mock_client_class):
    suggestion = ArtistSuggestion(artist="Noah Kahan", reason="r")
    mock_client = MagicMock()
    mock_client_class.return_value = mock_client
    ok_response = MagicMock()
    ok_response.parsed = ArtistSuggestions(suggestions=[suggestion])
    mock_client.models.generate_content.side_effect = [
        errors.ServerError(503, {"error": {"code": 503, "message": "high demand", "status": "UNAVAILABLE"}}),
        ok_response,
    ]

    result = suggest_artists([{"name": "Song A", "artists": [{"name": "Artist A"}]}])

    assert result == [suggestion]
    models_tried = [call.kwargs["model"] for call in mock_client.models.generate_content.call_args_list]
    assert models_tried == list(MODEL_FALLBACK_CHAIN[:2])


@patch("app.llm.client.genai.Client")
def test_suggest_artists_raises_when_every_model_fails(mock_client_class):
    mock_client = MagicMock()
    mock_client_class.return_value = mock_client
    mock_client.models.generate_content.side_effect = errors.ClientError(
        404, {"error": {"code": 404, "message": "not found", "status": "NOT_FOUND"}}
    )

    with pytest.raises(errors.APIError):
        suggest_artists([{"name": "Song A", "artists": [{"name": "Artist A"}]}])

    assert mock_client.models.generate_content.call_count == len(MODEL_FALLBACK_CHAIN)
