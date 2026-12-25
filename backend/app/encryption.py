import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import String
from sqlalchemy.types import TypeDecorator

from app.config import settings

_fernet = Fernet(base64.urlsafe_b64encode(hashlib.sha256(f"attune-tokens:{settings.session_secret}".encode()).digest()))


class EncryptedString(TypeDecorator):
    """Text encrypted in the database with a key made from SESSION_SECRET."""

    impl = String
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return _fernet.encrypt(value.encode()).decode() if value else value

    def process_result_value(self, value, dialect):
        if not value:
            return value
        try:
            return _fernet.decrypt(value.encode()).decode()
        except InvalidToken:
            # Saved before encryption, or with another secret. Spotify refuses the latter, so the user logs in again.
            return value
