import httpx
import respx

from app.sources.reccobeats import get_audio_features, lookup_by_isrc

URL = "https://api.reccobeats.com/v1/audio-features"


def _features(spotify_id: str) -> dict:
    return {
        "id": "rb-" + spotify_id,
        "href": f"https://open.spotify.com/track/{spotify_id}",
        "energy": 0.5,
        "valence": 0.4,
        "danceability": 0.6,
        "acousticness": 0.2,
        "tempo": 120.0,
        "instrumentalness": 0.0,
        "speechiness": 0.05,
        "liveness": 0.1,
    }


@respx.mock
def test_get_audio_features_batches_by_40():
    ids = [f"s{i}" for i in range(41)]

    def respond(request):
        batch = request.url.params["ids"].split(",")
        return httpx.Response(200, json={"content": [_features(spotify_id) for spotify_id in batch]})

    route = respx.get(URL).mock(side_effect=respond)

    result = get_audio_features(ids)

    assert route.call_count == 2
    assert len(result) == 41
    assert result["s40"] == {
        "energy": 0.5,
        "valence": 0.4,
        "danceability": 0.6,
        "acousticness": 0.2,
        "tempo": 120.0,
        "instrumentalness": 0.0,
        "speechiness": 0.05,
    }


@respx.mock
def test_get_audio_features_returns_empty_on_failure():
    respx.get(URL).mock(side_effect=httpx.ConnectTimeout("down"))

    assert get_audio_features(["s1"]) == {}


@respx.mock
def test_lookup_by_isrc_returns_spotify_id_and_features():
    def respond(request):
        isrcs = request.url.params["ids"].split(",")
        return httpx.Response(200, json={"content": [{**_features(f"sp{isrc}"), "isrc": isrc} for isrc in isrcs if isrc != "MISSING"]})

    route = respx.get(URL).mock(side_effect=respond)

    result = lookup_by_isrc([f"I{i}" for i in range(40)] + ["MISSING"])

    assert route.call_count == 2
    assert result["I3"]["spotify_id"] == "spI3"
    assert result["I3"]["features"]["energy"] == 0.5
    assert "MISSING" not in result


@respx.mock
def test_lookup_by_isrc_returns_empty_on_failure():
    respx.get(URL).mock(return_value=httpx.Response(429))

    assert lookup_by_isrc(["I1"]) == {}
