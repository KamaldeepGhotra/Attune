from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from app.engine import store
from app.models import Artist, Song


def _sync_map(function, items):
    return list(map(function, items))


@patch("app.engine.store.search_artist")
def test_store_artist_by_name_uses_db_before_deezer(mock_search, test_db_session):
    mock_search.return_value = {"id": 1, "name": "Zach Bryan", "nb_fan": 127_082}

    first = store.artists_by_names(test_db_session, ["Zach Bryan"], _sync_map)
    second = store.artists_by_names(test_db_session, ["zach bryan"], _sync_map)

    assert first["Zach Bryan"].deezer_id == 1
    assert second["zach bryan"].deezer_id == 1
    mock_search.assert_called_once()


@patch("app.engine.store.related_artists")
def test_store_related_refetches_after_30_days(mock_related, test_db_session):
    mock_related.return_value = [{"id": 2, "name": "Sam Barber", "nb_fan": 12_676}]
    stale = Artist(
        deezer_id=1,
        name="Zach Bryan",
        name_key="zach bryan",
        nb_fan=1,
        related_ids=[99],
        related_fetched_at=datetime.now(timezone.utc) - timedelta(days=31),
    )
    fresh = Artist(
        deezer_id=3,
        name="Noah Kahan",
        name_key="noah kahan",
        nb_fan=1,
        related_ids=[2],
        related_fetched_at=datetime.now(timezone.utc) - timedelta(days=1),
    )
    test_db_session.add_all([stale, fresh])
    test_db_session.commit()

    result = store.related_for(test_db_session, [stale, fresh], _sync_map)

    mock_related.assert_called_once_with(1)
    assert [artist.name for artist in result[1]] == ["Sam Barber"]
    assert [artist.name for artist in result[3]] == ["Sam Barber"]
    assert test_db_session.get(Artist, 1).related_ids == [2]


@patch("app.engine.store.get_audio_features")
def test_fill_features_marks_missing_as_checked(mock_features, test_db_session):
    mock_features.return_value = {"s1": {"energy": 0.8, "valence": 0.6, "danceability": 0.5, "acousticness": 0.1, "tempo": 120.0, "instrumentalness": 0.0, "speechiness": 0.1}}
    songs = store.save_songs(
        test_db_session,
        [{"id": "s1", "name": "A", "artists": [{"name": "X"}]}, {"id": "s2", "name": "B", "artists": [{"name": "Y"}]}],
    )

    store.fill_features(test_db_session, songs)
    store.fill_features(test_db_session, songs)

    assert test_db_session.get(Song, "s1").energy == 0.8
    assert test_db_session.get(Song, "s2").features_checked_at is not None
    mock_features.assert_called_once_with(["s1", "s2"])


@patch("app.engine.store.related_artists")
def test_related_for_handles_an_artist_in_two_lists(mock_related, test_db_session):
    test_db_session.autoflush = False  # like the app's SessionLocal
    mock_related.return_value = [{"id": 2, "name": "Sam Barber", "nb_fan": 12_676}]
    seeds = [Artist(deezer_id=1, name="Zach Bryan", name_key="zach bryan", nb_fan=1), Artist(deezer_id=3, name="Noah Kahan", name_key="noah kahan", nb_fan=1)]
    test_db_session.add_all(seeds)
    test_db_session.commit()

    result = store.related_for(test_db_session, seeds, _sync_map)

    assert [artist.name for artist in result[1]] == ["Sam Barber"]
    assert [artist.name for artist in result[3]] == ["Sam Barber"]
    assert test_db_session.query(Artist).filter_by(deezer_id=2).count() == 1


def test_save_songs_tolerates_the_same_song_twice(test_db_session):
    test_db_session.autoflush = False  # like the app's SessionLocal
    track = {"id": "s1", "name": "Indigo", "artists": [{"name": "Sam Barber"}]}

    songs = store.save_songs(test_db_session, [track, track])

    assert [song.spotify_id for song in songs] == ["s1", "s1"]
    assert test_db_session.query(Song).count() == 1


def test_save_songs_keeps_sound_data_when_updating(test_db_session):
    track = {"id": "s1", "name": "Indigo", "artists": [{"name": "Sam Barber"}]}
    store.save_songs(test_db_session, [track])
    test_db_session.get(Song, "s1").energy = 0.4
    test_db_session.commit()

    store.save_songs(test_db_session, [{**track, "name": "Indigo (feat. Avery Anna)"}])

    song = test_db_session.get(Song, "s1")
    assert song.name == "Indigo (feat. Avery Anna)"
    assert song.energy == 0.4


def test_a_deezer_outage_does_not_hide_an_artist_for_good(test_db_session):
    from app.sources.deezer import DeezerUnavailable

    with patch("app.engine.store.search_artist", side_effect=DeezerUnavailable()):
        assert store.artists_by_names(test_db_session, ["Sam Barber"], _sync_map) == {}
    with patch("app.engine.store.search_artist", return_value={"id": 7, "name": "Sam Barber", "nb_fan": 12_676}) as mock_search:
        found = store.artists_by_names(test_db_session, ["Sam Barber"], _sync_map)

    mock_search.assert_called_once()
    assert found["Sam Barber"].deezer_id == 7


@patch("app.engine.store.search_artist")
def test_name_lookup_ignores_same_named_artists_cached_from_related_lists(mock_search, test_db_session):
    test_db_session.add(Artist(deezer_id=1, name="Mahalia", name_key="mahalia", nb_fan=6))
    test_db_session.commit()
    mock_search.return_value = {"id": 2, "name": "Mahalia", "nb_fan": 120_000}

    found = store.artists_by_names(test_db_session, ["Mahalia"], _sync_map)

    assert found["Mahalia"].deezer_id == 2


def _two_bks(db):
    """Deezer has two artists called BK, and the search picked the one with more fans."""
    from app.models import ArtistName

    db.add_all([Artist(deezer_id=1, name="Bk", name_key="bk", nb_fan=67), ArtistName(name_key="bk", deezer_id=1)])
    db.commit()


@patch("app.engine.store.get_artist", return_value={"id": 2, "name": "BK", "nb_fan": 9})
@patch("app.engine.store.track_by_isrc", return_value={"artist": {"id": 2, "name": "BK"}, "contributors": []})
def test_saved_songs_correct_a_same_named_artist(mock_track, mock_artist, test_db_session):
    _two_bks(test_db_session)

    store.check_artists(test_db_session, {"bk": ["I1", "I2", "I3"]}, _sync_map)
    store.check_artists(test_db_session, {"bk": ["I1", "I2", "I3"]}, _sync_map)

    assert store.artists_by_names(test_db_session, ["BK"], _sync_map)["BK"].deezer_id == 2
    assert mock_track.call_count == 3  # checked once, then remembered


@patch("app.engine.store.track_by_isrc")
def test_an_artist_one_saved_song_belongs_to_is_kept(mock_track, test_db_session):
    _two_bks(test_db_session)
    mock_track.side_effect = lambda isrc: {
        "I1": {"artist": {"id": 2, "name": "BK"}},
        "I2": {"artist": {"id": 5, "name": "Someone"}, "contributors": [{"id": 5}, {"id": 1}]},
    }[isrc]

    store.check_artists(test_db_session, {"bk": ["I1", "I2"]}, _sync_map)

    assert store.artists_by_names(test_db_session, ["BK"], _sync_map)["BK"].deezer_id == 1


@patch("app.engine.store.track_by_isrc", return_value=None)
def test_artists_are_checked_again_when_deezer_gave_no_answer(mock_track, test_db_session):
    _two_bks(test_db_session)

    store.check_artists(test_db_session, {"bk": ["I1"]}, _sync_map)
    store.check_artists(test_db_session, {"bk": ["I1"]}, _sync_map)

    assert mock_track.call_count == 2


@patch("app.engine.store.track_by_isrc", return_value={"artist": {"id": 2, "name": "Daniel Caesar"}})
def test_a_well_followed_artist_is_not_swapped_for_a_stray_duplicate_page(mock_track, test_db_session):
    from app.models import ArtistName

    test_db_session.add_all(
        [Artist(deezer_id=1, name="Daniel Caesar", name_key="daniel caesar", nb_fan=431_026), ArtistName(name_key="daniel caesar", deezer_id=1)]
    )
    test_db_session.commit()

    store.check_artists(test_db_session, {"daniel caesar": ["I1"]}, _sync_map)

    assert store.artists_by_names(test_db_session, ["Daniel Caesar"], _sync_map)["Daniel Caesar"].deezer_id == 1
