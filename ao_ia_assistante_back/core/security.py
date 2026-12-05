# core/security.py
#
# Hachage des mots de passe (bcrypt) et émission / vérification des jetons JWT (HS256).

from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from core.config import get_settings

# bcrypt ne prend en compte que les 72 premiers octets du mot de passe.
_BCRYPT_MAX_BYTES = 72


class InvalidTokenError(Exception):
    """Jeton absent, mal formé, mal signé ou expiré."""


def _to_bcrypt_bytes(password: str) -> bytes:
    return password.encode("utf-8")[:_BCRYPT_MAX_BYTES]


def hash_password(password: str) -> str:
    return bcrypt.hashpw(_to_bcrypt_bytes(password), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, hashed_password: str) -> bool:
    try:
        return bcrypt.checkpw(_to_bcrypt_bytes(password), hashed_password.encode("utf-8"))
    except ValueError:
        # Hash stocké invalide : on refuse plutôt que de lever une 500.
        return False


def create_access_token(subject: str, expires_minutes: int | None = None) -> tuple[str, int]:
    """
    Crée un jeton d'accès signé pour `subject` (l'id de l'utilisateur).

    Returns:
        (jeton, durée de validité en secondes)
    """
    settings = get_settings()
    minutes = expires_minutes if expires_minutes is not None else settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES
    now = datetime.now(timezone.utc)
    payload = {
        "sub": subject,
        "iat": now,
        "exp": now + timedelta(minutes=minutes),
        "type": "access",
    }
    token = jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
    return token, minutes * 60


def decode_access_token(token: str) -> str:
    """Vérifie la signature et l'expiration du jeton, et retourne son `sub` (id utilisateur)."""
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.JWT_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
            options={"require": ["sub", "exp"]},
        )
    except jwt.PyJWTError as exc:
        raise InvalidTokenError(str(exc)) from exc

    if payload.get("type") != "access":
        raise InvalidTokenError("Type de jeton invalide")
    return str(payload["sub"])
