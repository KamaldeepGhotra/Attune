import httpx
import pytest
import respx

from app.sources import listenbrainz

LOOKUP = "https://labs.api.listenbrainz.org/acr-lookup/json"
SIMILAR = "https://labs.api.listenbrainz.org/similar-recordings/json"
HEADLINES = ("Drake", "headlines")


@pytest.fixture(autouse=True)
def fresh():
    listenbrainz.clear_memory()
    yield
    listenbrainz.clear_memory()


def _similar(name, artist, score):
    return {"recording_name": name, "artist_credit_name": artist, "score": score, "reference_mbid": "m1"}


@respx.mock
def test_similar_songs_are_scored_against_the_closest_one_and_remembered():
    lookup = respx.post(LOOKUP).mock(return_value=httpx.Response(200, json=[{"index": 0, "recording_mbid": "m1"}]))
    respx.post(SIMILAR).mock(
        return_value=httpx.Response(200, json=[_similar("Bandit", "Don Toliver", 40), _similar("Type Shit", "Future", 20), _similar(None, None, 10)])
    )

    expected = [("Don Toliver", "Bandit", 1.0), ("Future", "Type Shit", 0.5)]
    assert listenbrainz.similar_songs([HEADLINES, ("Sukha", "ban")], map) == {HEADLINES: expected, ("Sukha", "ban"): []}
    assert listenbrainz.similar_songs([HEADLINES], map) == {HEADLINES: expected}
    assert lookup.call_count == 1


@respx.mock
def test_a_failed_request_is_not_remembered():
    lookup = respx.post(LOOKUP).mock(return_value=httpx.Response(500))

    assert listenbrainz.similar_songs([HEADLINES], map) == {}
    listenbrainz.similar_songs([HEADLINES], map)

    assert lookup.call_count == 2
