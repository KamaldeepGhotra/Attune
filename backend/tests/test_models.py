import pytest
from sqlalchemy import BigInteger, create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.db import Base
from app.models import Artist, Song, User, UserSong


def _session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def test_create_and_query_user():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()

    user = User(
        spotify_user_id="spotify_abc123",
        access_token="token",
        refresh_token="refresh",
        is_demo=True,
    )
    session.add(user)
    session.commit()

    fetched = session.query(User).filter_by(spotify_user_id="spotify_abc123").one()

    assert fetched.is_demo is True
    assert fetched.access_token == "token"
    assert fetched.connected_at is not None


def test_artist_round_trip_with_related_ids():
    session = _session()
    session.add(Artist(deezer_id=7, name="Sam Barber", name_key="sam barber", nb_fan=12676, related_ids=[1, 2]))
    session.commit()

    artist = session.get(Artist, 7)

    assert artist.related_ids == [1, 2]
    assert artist.fetched_at is not None


def test_song_features_are_optional():
    session = _session()
    session.add(Song(spotify_id="s1", name="Indigo", artists=[{"name": "Sam Barber", "id": "a1"}]))
    session.commit()

    song = session.get(Song, "s1")

    assert song.energy is None
    assert song.features_checked_at is None
    assert song.artists == [{"name": "Sam Barber", "id": "a1"}]


def test_user_song_is_unique_per_user_and_song():
    session = _session()
    user = User(spotify_user_id="u1", access_token="a", refresh_token="r")
    session.add(user)
    session.commit()
    session.add(UserSong(user_id=user.id, spotify_id="s1"))
    session.commit()

    session.add(UserSong(user_id=user.id, spotify_id="s1"))
    with pytest.raises(IntegrityError):
        session.commit()


def test_deezer_ids_use_64_bit_columns():
    # Deezer song IDs pass 3,900,000,000, beyond a 32-bit INTEGER in Postgres (SQLite doesn't enforce it).
    assert isinstance(Artist.__table__.c.deezer_id.type, BigInteger)
    assert isinstance(Song.__table__.c.deezer_id.type, BigInteger)
    assert isinstance(Song.__table__.c.deezer_artist_id.type, BigInteger)


def test_library_song_is_unique_per_user_song_and_source(test_db_session):
    import pytest
    from sqlalchemy.exc import IntegrityError

    from app.models import LibrarySong, LibrarySync, User

    user = User(spotify_user_id="lib-user")
    test_db_session.add(user)
    test_db_session.commit()
    test_db_session.add_all(
        [
            LibrarySong(user_id=user.id, spotify_id="s1", source="liked"),
            LibrarySong(user_id=user.id, spotify_id="s1", source="playlist-1"),
            LibrarySync(user_id=user.id, status="running"),
        ]
    )
    test_db_session.commit()

    test_db_session.add(LibrarySong(user_id=user.id, spotify_id="s1", source="liked"))
    with pytest.raises(IntegrityError):
        test_db_session.commit()


def test_missing_columns_are_added_to_an_existing_database():
    from sqlalchemy import create_engine, inspect, text

    from app.db import add_missing_columns

    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE library_songs (id INTEGER PRIMARY KEY, spotify_id VARCHAR)"))
        connection.execute(text("INSERT INTO library_songs (spotify_id) VALUES ('keep')"))

        connection.execute(text("CREATE TABLE artist_names (name_key VARCHAR PRIMARY KEY, deezer_id BIGINT)"))

        add_missing_columns(connection)
        add_missing_columns(connection)  # safe on every start

        assert "added_at" in {column["name"] for column in inspect(connection).get_columns("library_songs")}
        assert "checked_at" in {column["name"] for column in inspect(connection).get_columns("artist_names")}
        assert connection.execute(text("SELECT spotify_id FROM library_songs")).scalar() == "keep"
