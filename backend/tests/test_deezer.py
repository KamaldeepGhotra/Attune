from unittest.mock import patch

import httpx
import respx

from app.sources import deezer
from app.sources.deezer import RateLimiter

DEEZER = "https://api.deezer.com"


def _artist(artist_id: int, name: str, fans: int) -> dict:
    return {"id": artist_id, "name": name, "nb_fan": fans, "picture": "x"}


@respx.mock
def test_search_artist_prefers_exact_name_with_most_fans():
    respx.get(f"{DEEZER}/search/artist").mock(
        return_value=httpx.Response(
            200,
            json={"data": [_artist(1, "Mahalia", 6), _artist(2, "Mahalia", 120_000), _artist(3, "Mahalia Jackson", 9)]},
        )
    )

    assert deezer.search_artist("mahalia") == {"id": 2, "name": "Mahalia", "nb_fan": 120_000}


@respx.mock
def test_search_artist_returns_none_without_exact_match():
    respx.get(f"{DEEZER}/search/artist").mock(
        return_value=httpx.Response(200, json={"data": [_artist(3, "Mahalia Jackson", 9)]})
    )

    assert deezer.search_artist("Mahalia") is None


@respx.mock
def test_related_artists_maps_fields():
    respx.get(f"{DEEZER}/artist/5/related").mock(
        return_value=httpx.Response(200, json={"data": [_artist(7, "Sam Barber", 12_676)]})
    )

    assert deezer.related_artists(5) == [{"id": 7, "name": "Sam Barber", "nb_fan": 12_676}]


@respx.mock
def test_top_songs_returns_items():
    item = {"id": 99, "title": "Indigo", "rank": 500_000, "artist": {"id": 7, "name": "Sam Barber"}}
    route = respx.get(f"{DEEZER}/artist/7/top").mock(return_value=httpx.Response(200, json={"data": [item]}))

    assert deezer.top_songs(7) == [item]
    assert route.calls.last.request.url.params["limit"] == "50"


@respx.mock
def test_deezer_retries_once_after_quota_error():
    respx.get(f"{DEEZER}/artist/5/related").mock(
        side_effect=[
            httpx.Response(200, json={"error": {"type": "Exception", "message": "Quota limit exceeded", "code": 4}}),
            httpx.Response(200, json={"data": [_artist(7, "Sam Barber", 1)]}),
        ]
    )

    with patch("app.sources.deezer.time.sleep") as sleep:
        result = deezer.related_artists(5)

    assert [artist["id"] for artist in result] == [7]
    sleep.assert_any_call(1)


@respx.mock
def test_deezer_failure_returns_empty():
    respx.get(f"{DEEZER}/artist/5/related").mock(return_value=httpx.Response(500))

    assert deezer.related_artists(5) == []


def test_rate_limiter_blocks_the_call_over_the_limit():
    clock = [100.0]
    slept = []

    def fake_sleep(seconds):
        slept.append(seconds)
        clock[0] += seconds

    limiter = RateLimiter(2, 5.0)
    with patch("app.sources.deezer.time.monotonic", lambda: clock[0]), patch(
        "app.sources.deezer.time.sleep", fake_sleep
    ):
        limiter.acquire()
        clock[0] += 1.0
        limiter.acquire()
        limiter.acquire()

    assert slept == [4.0]


@respx.mock
def test_search_artist_raises_when_deezer_is_unavailable():
    import pytest

    respx.get(f"{DEEZER}/search/artist").mock(return_value=httpx.Response(503))

    with pytest.raises(deezer.DeezerUnavailable):
        deezer.search_artist("Sam Barber")


@respx.mock
def test_track_details_returns_song_with_isrc():
    respx.get(f"{DEEZER}/track/99").mock(return_value=httpx.Response(200, json={"id": 99, "isrc": "USX1", "title": "Indigo"}))

    assert deezer.track_details(99)["isrc"] == "USX1"


@respx.mock
def test_track_details_returns_none_on_failure():
    respx.get(f"{DEEZER}/track/99").mock(return_value=httpx.Response(500))

    assert deezer.track_details(99) is None


@respx.mock
def test_background_threads_use_the_smaller_background_budget():
    import threading

    respx.get(f"{DEEZER}/artist/5/related").mock(return_value=httpx.Response(200, json={"data": []}))
    lanes = []

    def call_in_background():
        deezer.mark_background_thread()
        deezer.related_artists(5)

    with patch.object(deezer._background_limiter, "acquire", side_effect=lambda: lanes.append("background")), patch.object(
        deezer._limiter, "acquire", side_effect=lambda: lanes.append("shared")
    ):
        deezer.related_artists(5)
        worker = threading.Thread(target=call_in_background)
        worker.start()
        worker.join()

    assert lanes == ["shared", "background", "shared"]


@respx.mock
def test_search_song_takes_the_most_popular_real_match():
    from app.sources.deezer import search_song

    song = lambda id, title, artist, rank: {"id": id, "title": title, "artist": {"name": artist}, "rank": rank}
    respx.get("https://api.deezer.com/search").mock(
        return_value=httpx.Response(
            200,
            json={"data": [song(1, "Type Shit", "Future", 2), song(2, "Type Shit", "Future", 9), song(3, "Type Shit", "Cover Band", 99), song(4, "Other", "Future", 99)]},
        )
    )

    assert search_song("Future, Metro Boomin", "Type Shit")["id"] == 2
    assert search_song("Nobody", "Type Shit") is None


@respx.mock
def test_track_by_isrc_and_artist_lookup():
    respx.get(f"{DEEZER}/track/isrc:QZDA1").mock(return_value=httpx.Response(200, json={"id": 1, "artist": {"id": 2, "name": "BK"}}))
    respx.get(f"{DEEZER}/artist/2").mock(return_value=httpx.Response(200, json=_artist(2, "BK", 9)))

    assert deezer.track_by_isrc("QZDA1")["artist"]["id"] == 2
    assert deezer.get_artist(2) == {"id": 2, "name": "BK", "nb_fan": 9}
