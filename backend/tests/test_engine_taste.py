import pytest

from app.engine.taste import ReferenceSong, distance, score, vector

CALM = {"energy": 0.2, "valence": 0.3, "danceability": 0.3, "acousticness": 0.9, "tempo": 80.0, "speechiness": 0.03, "instrumentalness": 0.0}
LOUD = {"energy": 0.9, "valence": 0.7, "danceability": 0.8, "acousticness": 0.05, "tempo": 128.0, "speechiness": 0.1, "instrumentalness": 0.0}


def _ref(name, features):
    return ReferenceSong(name=name, artist="A", vector=vector(features))


def test_vector_scales_tempo_and_drops_missing_values():
    assert vector({"energy": 0.5, "tempo": 300.0, "valence": None}) == {"energy": 0.5, "tempo": 1.0}
    assert vector(None) is None
    assert vector({"valence": None}) is None


def test_distance_is_zero_for_the_same_song_and_at_most_one():
    assert distance(vector(CALM), vector(CALM)) == 0
    assert 0 < distance(vector(CALM), vector(LOUD)) <= 1


def test_distance_uses_only_shared_keys():
    assert distance({"energy": 0.5}, {"energy": 0.7, "valence": 0.1}) == pytest.approx(0.2)
    assert distance({"energy": 0.5}, {"valence": 0.1}) is None


def test_score_is_one_next_to_an_identical_song_and_names_the_nearest():
    result = score(CALM, [_ref("Loud", LOUD), _ref("Calm", CALM)], k=1)

    assert result == (1.0, _ref("Calm", CALM))


def test_score_prefers_candidates_near_the_reference():
    reference = [_ref(f"Calm {i}", CALM) for i in range(5)]

    assert score(CALM, reference)[0] > score(LOUD, reference)[0]


def test_score_averages_the_k_nearest_even_with_fewer_references():
    result = score(CALM, [_ref("Calm", CALM), _ref("Loud", LOUD)], k=10)

    assert result[0] == pytest.approx(1 - distance(vector(CALM), vector(LOUD)) / 2)


def test_score_is_none_without_sound_data_or_reference():
    assert score(None, [_ref("Calm", CALM)]) is None
    assert score(CALM, []) is None
