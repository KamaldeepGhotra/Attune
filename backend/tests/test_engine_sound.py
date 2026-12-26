from app.engine import sound


def test_fit_is_neutral_without_features():
    assert sound.fit(None, {"energy": 0.5}) == 0.5
    assert sound.fit({"energy": 0.5}, None) == 0.5


def test_fit_is_higher_for_closer_sound():
    target = {"energy": 0.8, "valence": 0.7, "tempo": 128}
    close = {"energy": 0.75, "valence": 0.65, "tempo": 124}
    far = {"energy": 0.2, "valence": 0.1, "tempo": 70}

    assert sound.fit(close, target) > sound.fit(far, target)
    assert 0 <= sound.fit(far, target) <= 1


def test_chip_target_merges_chosen_chips():
    target = sound.chip_target(mood="chill", energy="low", activity=None)

    assert target["energy"] < 0.35
    assert sound.chip_target(None, None, None) is None


def test_every_existing_chip_has_a_target():
    for mood in ("chill", "happy", "melancholic", "aggressive", "romantic", "energetic"):
        assert sound.chip_target(mood, None, None)
    for energy in ("low", "medium", "high"):
        assert sound.chip_target(None, energy, None)
    for activity in ("workout", "study", "relax", "party", "commute"):
        assert sound.chip_target(None, None, activity)


def test_tags_for_upbeat_dance_track():
    features = {"energy": 0.8, "valence": 0.7, "danceability": 0.8, "acousticness": 0.1, "tempo": 124.4}

    assert sound.tags(features) == ["High energy", "Upbeat", "Danceable"]


def test_tags_for_quiet_acoustic_track_include_tempo():
    features = {"energy": 0.2, "valence": 0.45, "danceability": 0.5, "acousticness": 0.8, "tempo": 92.6}

    assert sound.tags(features) == ["Mellow", "Acoustic", "93 BPM"]


def test_tags_without_features_are_empty():
    assert sound.tags(None) == []


def test_energy_chip_only_accepts_songs_in_its_range():
    assert sound.matches_energy({"energy": 0.3}, "low")
    assert not sound.matches_energy({"energy": 0.73}, "low")
    assert sound.matches_energy({"energy": 0.55}, "medium")
    assert not sound.matches_energy({"energy": 0.9}, "medium")
    assert sound.matches_energy({"energy": 0.9}, "high")
    assert not sound.matches_energy({"energy": 0.4}, "high")
    assert not sound.matches_energy(None, "low")
