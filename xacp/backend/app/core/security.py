"""Security utilities: credential encryption, JWT, password hashing."""

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import bcrypt
from cryptography.fernet import Fernet
from jose import JWTError, jwt
from pydantic import BaseModel

from app.config import settings


# === Password Hashing (direct bcrypt; passlib is incompatible with bcrypt>=5) ===
_BCRYPT_MAX_BYTES = 72


def hash_password(password: str) -> str:
    """Hash a plaintext password with bcrypt (truncated to 72 bytes)."""
    pw = password.encode("utf-8")[:_BCRYPT_MAX_BYTES]
    return bcrypt.hashpw(pw, bcrypt.gensalt()).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a password against its bcrypt hash."""
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8")[:_BCRYPT_MAX_BYTES],
            hashed_password.encode("utf-8"),
        )
    except (ValueError, TypeError):
        return False


# === JWT ===
class TokenPayload(BaseModel):
    """JWT payload structure."""

    sub: str
    role: str
    exp: int
    type: str = "access"  # access | refresh


def create_access_token(subject: str, role: str) -> str:
    """Create a short-lived access token."""
    expire = datetime.now(timezone.utc) + timedelta(
        minutes=settings.jwt_access_token_expire_minutes
    )
    payload = TokenPayload(
        sub=subject,
        role=role,
        exp=int(expire.timestamp()),
        type="access",
    )
    return jwt.encode(
        payload.model_dump(), settings.secret_key, algorithm=settings.jwt_algorithm
    )


def create_refresh_token(subject: str, role: str) -> str:
    """Create a long-lived refresh token."""
    expire = datetime.now(timezone.utc) + timedelta(
        days=settings.jwt_refresh_token_expire_days
    )
    payload = TokenPayload(
        sub=subject,
        role=role,
        exp=int(expire.timestamp()),
        type="refresh",
    )
    return jwt.encode(
        payload.model_dump(), settings.secret_key, algorithm=settings.jwt_algorithm
    )


def decode_token(token: str) -> Optional[TokenPayload]:
    """Decode and validate a JWT. Returns None if invalid."""
    try:
        payload = jwt.decode(
            token, settings.secret_key, algorithms=[settings.jwt_algorithm]
        )
        return TokenPayload(**payload)
    except JWTError:
        return None


# === Credential Encryption (envelope encryption) ===
def _get_fernet() -> Fernet:
    """Create a Fernet instance from the configured key."""
    # Ensure 32-byte URL-safe base64 key
    key = settings.encryption_key.encode()
    if len(key) < 32:
        raise ValueError("ENCRYPTION_KEY must be at least 32 bytes")
    # Derive a proper Fernet key (URL-safe base64 of 32 bytes)
    import base64

    raw = base64.urlsafe_b64encode(key[:32])
    return Fernet(raw)


def encrypt_credential(plaintext: str) -> str:
    """Encrypt a credential for storage."""
    f = _get_fernet()
    return f.encrypt(plaintext.encode()).decode()


def decrypt_credential(ciphertext: str) -> str:
    """Decrypt a stored credential."""
    f = _get_fernet()
    return f.decrypt(ciphertext.encode()).decode()


def mask_credential(ciphertext: str, visible_chars: int = 4) -> str:
    """Return a masked version of a credential for display."""
    if not ciphertext:
        return ""
    if len(ciphertext) <= visible_chars * 2:
        return "*" * len(ciphertext)
    return f"{ciphertext[:visible_chars]}{'*' * (len(ciphertext) - visible_chars * 2)}{ciphertext[-visible_chars:]}"


# === Cookie masking for logs ===
def mask_cookie(cookie: str) -> str:
    """Mask a cookie for safe logging."""
    if not cookie:
        return ""
    return f"{cookie[:8]}{'*' * 20}{cookie[-4:]}" if len(cookie) > 12 else "***"
