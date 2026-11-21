from unittest.mock import patch

import httpx

from app.engine import seeds
from app.engine.seeds import Seed


def _artists(*names):
    return [{"id": name, "name": name} for name in names]


def _tracks(*artist_names):
    return [{"id": f"t{i}", "name": f"Song {i}", "artists": [{"name": name}]} for i, name in enumerate(artist_names)]


@patch("app.engine.seeds.get_top_artists")
def test_for_you_seeds_merge_ranges_and_weight_by_rank(mock_top_artists):
    mock_top_artists.side_effect = lambda token, time_range, limit: {
        "medium_term": _artists("Zach Bryan", "Drake", "Noah Kahan"),
        "short_term": _artists("Drake", "Olivia Dean", "Khalid"),
    }[time_range]

    result = seeds.for_you("token")

    assert result[0] == Seed("Drake", 1 / 2 + 1)
    assert [seed.name for seed in result][:2] == ["Drake", "Zach Bryan"]
    assert {seed.name for seed in result} == {"Zach Bryan", "Drake", "Noah Kahan", "Olivia Dean", "Khalid"}


@patch("app.engine.seeds.get_saved_tracks")
@patch("app.engine.seeds.get_recently_played_tracks")
@patch("app.engine.seeds.get_top_artists")
def test_for_you_seeds_fall_back_to_recently_played_then_liked(mock_top_artists, mock_recent, mock_saved):
    mock_top_artists.return_value = []
    forbidden = httpx.Request("GET", "https://api.spotify.com/v1/me/player/recently-played")
    mock_recent.side_effect = httpx.HTTPStatusError("old scope", request=forbidden, response=httpx.Response(403, request=forbidden))
    mock_saved.return_value = _tracks("Sam Barber", "Sam Barber", "Wyatt Flores", "Dom Ellis")

    result = seeds.for_you("token")

    assert [seed.name for seed in result] == ["Sam Barber", "Wyatt Flores", "Dom Ellis"]


@patch("app.engine.seeds.get_saved_tracks", return_value=[])
@patch("app.engine.seeds.get_recently_played_tracks", return_value=[])
@patch("app.engine.seeds.get_top_artists", return_value=[])
def test_for_you_seeds_can_be_empty(*_):
    assert seeds.for_you("token") == []


def test_from_tracks_weights_by_song_count():
    result = seeds.from_tracks(_tracks("Avicii", "MGMT", "Avicii"))

    assert result == [Seed("Avicii", 2), Seed("MGMT", 1)]


def test_blend_gives_primary_seeds_most_of_the_weight():
    result = seeds.blend([Seed("Diljit Dosanjh", 1)], [Seed("Drake", 3), Seed("Zach Bryan", 1)])

    weights = {seed.name: seed.weight for seed in result}
    assert weights["Diljit Dosanjh"] == 0.7
    assert abs(weights["Drake"] - 0.225) < 1e-9
    assert result[0].name == "Diljit Dosanjh"
