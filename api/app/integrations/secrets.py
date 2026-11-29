"""The few secrets NxtRole must be able to read again are encrypted with the app key
(D-066). Everything else is only ever hashed."""

from cryptography.fernet import Fernet, InvalidToken

from app.config import SETUP_HINT, Settings
from app.core.errors import AppError


def _fernet(settings: Settings) -> Fernet:
    if settings.app_encryption_key is None:
        raise AppError("not_set_up", f"APP_ENCRYPTION_KEY is missing. {SETUP_HINT}", 503)
    return Fernet(settings.app_encryption_key.get_secret_value())


def encrypt(settings: Settings, value: str) -> str:
    return _fernet(settings).encrypt(value.encode()).decode()


def decrypt(settings: Settings, value: str) -> str:
    try:
        return _fernet(settings).decrypt(value.encode()).decode()
    except InvalidToken:
        raise AppError(
            "reconnect",
            "A stored secret could not be read: the encryption key changed. Connect again.",
            409,
        ) from None


# Marks a stored value as encrypted, so that older plain ones are still read.
SEALED = "sealed:"


def seal(settings: Settings, value: str) -> str:
    """Encrypts when a key is set; without one the value is kept as it is."""
    return SEALED + encrypt(settings, value) if settings.app_encryption_key else value


def unseal(settings: Settings, stored: str) -> str:
    return decrypt(settings, stored[len(SEALED) :]) if stored.startswith(SEALED) else stored
