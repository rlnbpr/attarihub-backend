import hashlib
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from passlib.context import CryptContext

from app.core.config import get_settings


pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def generate_login_token() -> str:
    """Generate a 6-digit OTP code for email login/registration."""
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


def create_customer_token(customer_id: int, tenant_slug: str, token_type: str = "access") -> str:
    settings = get_settings()
    minutes = (
        settings.jwt_access_expire_minutes
        if token_type == "access"
        else settings.jwt_refresh_expire_minutes
    )
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(customer_id),
        "tenant": tenant_slug,
        "type": token_type,
        "iat": now,
        "exp": now + timedelta(minutes=minutes),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_customer_token(token: str, expected_type: str = "access") -> dict | None:
    settings = get_settings()
    try:
        payload = jwt.decode(
            token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm]
        )
    except jwt.PyJWTError:
        return None
    if payload.get("type") != expected_type:
        return None
    return payload
