"""Password, JWT, agent-token and cookie-encryption primitives."""

import base64
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from cryptography.fernet import Fernet, InvalidToken
from passlib.context import CryptContext

from app.core.config import settings

PASSWORD_CONTEXT = CryptContext(schemes=["bcrypt"], deprecated="auto")
AGENT_TOKEN_PREFIX = "muse_"
AGENT_TOKEN_BYTES = 32


def hash_password(password: str) -> str:
    """Return a bcrypt hash for a human password."""
    return PASSWORD_CONTEXT.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Compare a plaintext password with a stored bcrypt hash."""
    try:
        return PASSWORD_CONTEXT.verify(password, password_hash)
    except ValueError:
        return False


def create_access_token(subject: str, role: str) -> str:
    """Issue a signed JWT for the given user id and role."""
    issued_at = datetime.now(timezone.utc)
    payload = {
        "sub": str(subject),
        "role": role,
        "iat": issued_at,
        "exp": issued_at + timedelta(minutes=settings.jwt_expire_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict:
    """Verify a JWT signature/expiry and reject non-user token scopes."""
    payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    if payload.get("scope") is not None or not payload.get("role"):
        raise jwt.InvalidTokenError("invalid access token")
    return payload


def generate_agent_token() -> str:
    """Create a high-entropy plaintext token; only its hash is persisted."""
    return f"{AGENT_TOKEN_PREFIX}{secrets.token_urlsafe(AGENT_TOKEN_BYTES)}"


def hash_agent_token(token: str) -> str:
    """Return the SHA-256 hex digest stored in agents.token_hash."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def verify_agent_token(token: str, token_hash: str) -> bool:
    """Constant-time comparison of a presented agent token and stored hash."""
    return hmac.compare_digest(hash_agent_token(token), token_hash)


def _secret_cipher() -> Fernet:
    """Keep the existing derivation so legacy data can be migrated without rewriting it."""
    root = settings.data_encryption_secret or settings.jwt_secret
    digest = hashlib.sha256(f"muse-secret:{root}".encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(value: str) -> str:
    """Encrypt a Muse cookie or other credential before database storage."""
    return _secret_cipher().encrypt(value.encode("utf-8")).decode("ascii")


def decrypt_secret(value: str) -> str:
    """Decrypt a stored credential; reject tampered ciphertext."""
    try:
        return _secret_cipher().decrypt(value.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError) as exc:
        raise ValueError("凭据密文无效") from exc


AGENT_BRIDGE_SCOPE = "agent_bridge"


def create_agent_bridge_jwt(agent_id: int, token_hash: str, ttl_days: int = 30) -> str:
    """Issue a scoped JWT bound to the current agent token hash prefix."""
    issued_at = datetime.now(timezone.utc)
    payload = {
        "sub": str(agent_id),
        "scope": AGENT_BRIDGE_SCOPE,
        "th": (token_hash or "")[:16],
        "iat": issued_at,
        "exp": issued_at + timedelta(days=ttl_days),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_agent_bridge_jwt(token: str) -> dict:
    """Verify a scoped bridge JWT and reject tokens minted for other scopes."""
    payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    if payload.get("scope") != AGENT_BRIDGE_SCOPE:
        raise jwt.InvalidTokenError("invalid token scope")
    return payload
