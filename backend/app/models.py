from datetime import datetime, timezone

from sqlalchemy import JSON, BigInteger, Boolean, DateTime, Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.encryption import EncryptedString


GUEST_PREFIX = "guest:"  # Spotify user IDs never contain a colon


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    spotify_user_id: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    access_token: Mapped[str] = mapped_column(EncryptedString, default="")
    refresh_token: Mapped[str] = mapped_column(EncryptedString, default="")
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    connected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    last_active_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    @property
    def is_guest(self) -> bool:
        """Someone using Attune from public playlist links, without a Spotify login."""
        return self.spotify_user_id.startswith(GUEST_PREFIX)


class Artist(Base):
    """A Deezer artist, shared by all users. Caches fan counts and "fans also like" links."""

    __tablename__ = "artists"

    deezer_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    name: Mapped[str] = mapped_column(String)
    name_key: Mapped[str] = mapped_column(String, index=True)
    nb_fan: Mapped[int] = mapped_column(Integer, default=0)
    related_ids: Mapped[list[int] | None] = mapped_column(JSON, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    related_fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ArtistName(Base):
    """Which Deezer artist a name resolved to when searched. Kept apart from `artists`, which also holds every
    artist seen in a "fans also like" list, so a same-named small artist can never stand in for the real one."""

    __tablename__ = "artist_names"

    name_key: Mapped[str] = mapped_column(String, primary_key=True)
    deezer_id: Mapped[int] = mapped_column(BigInteger)
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # against a user's saved songs


class Song(Base):
    """A Spotify song with Deezer details and ReccoBeats sound data, shared by all users."""

    __tablename__ = "songs"

    spotify_id: Mapped[str] = mapped_column(String, primary_key=True)
    deezer_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    isrc: Mapped[str | None] = mapped_column(String, nullable=True)
    name: Mapped[str] = mapped_column(String)
    artists: Mapped[list[dict]] = mapped_column(JSON, default=list)
    deezer_artist_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    image_url: Mapped[str | None] = mapped_column(String, nullable=True)
    spotify_url: Mapped[str | None] = mapped_column(String, nullable=True)
    uri: Mapped[str | None] = mapped_column(String, nullable=True)
    explicit: Mapped[bool] = mapped_column(Boolean, default=False)
    deezer_rank: Mapped[int | None] = mapped_column(Integer, nullable=True)
    energy: Mapped[float | None] = mapped_column(Float, nullable=True)
    valence: Mapped[float | None] = mapped_column(Float, nullable=True)
    danceability: Mapped[float | None] = mapped_column(Float, nullable=True)
    acousticness: Mapped[float | None] = mapped_column(Float, nullable=True)
    tempo: Mapped[float | None] = mapped_column(Float, nullable=True)
    instrumentalness: Mapped[float | None] = mapped_column(Float, nullable=True)
    speechiness: Mapped[float | None] = mapped_column(Float, nullable=True)
    features_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class UserSong(Base):
    """One row per song shown to a user: never show it again, and record what they did with it."""

    __tablename__ = "user_songs"
    __table_args__ = (UniqueConstraint("user_id", "spotify_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    spotify_id: Mapped[str] = mapped_column(String)
    shown_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    feedback: Mapped[str | None] = mapped_column(String, nullable=True)
    feedback_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    playlist_id: Mapped[str | None] = mapped_column(String, nullable=True)


class LibrarySong(Base):
    """A song the user keeps: in Liked Songs ("liked") or in a playlist they own (the playlist's ID)."""

    __tablename__ = "library_songs"
    __table_args__ = (UniqueConstraint("user_id", "spotify_id", "source"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    spotify_id: Mapped[str] = mapped_column(String)
    source: Mapped[str] = mapped_column(String)
    added_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # when the user saved it


class LibrarySync(Base):
    """The state of the user's latest library sync."""

    __tablename__ = "library_syncs"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True, autoincrement=False)
    status: Mapped[str] = mapped_column(String)  # running, done or failed
    songs: Mapped[int] = mapped_column(Integer, default=0)
    # When a sync last succeeded. The library rows from it stay in use while a newer sync runs or fails.
    last_done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
