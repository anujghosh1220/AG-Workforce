"""Founder authentication — PREPARED for hosted deployments.

Local mode stays deliberately unauthenticated + loopback-only (deps.owner).
When AUTH_ENABLED=true this module provides:

- PBKDF2-HMAC-SHA256 password hashing (stdlib, no new dependency).
- Stateless HMAC-signed session tokens with expiry (no server-side session
  store needed; revocation = rotate AUTH_TOKEN_SECRET or wait for expiry).
- A login endpoint and an `authenticated_owner` dependency.

Token format: base64url(json_payload).base64url(hmac_sha256(payload)).
Payload: {"sub": user_id, "exp": epoch}.

NOT YET WIRED into deps.owner — enabling AUTH_ENABLED swaps the dependency
in routes gradually; the middleware loopback guard remains the primary
local control. See PRODUCTION_SECURITY_CHECKLIST.md before hosted use.
"""
import base64
import hashlib
import hmac
import json
import secrets
import time

from app.core.config import get_settings

_PBKDF2_ITERATIONS = 200_000
_MAX_STORED_ITERS = 1_000_000  # reject absurd iteration counts in stored hashes


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(),
                             bytes.fromhex(salt), _PBKDF2_ITERATIONS)
    return f"pbkdf2${_PBKDF2_ITERATIONS}${salt}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, iters, salt, hexdk = stored.split("$")
        if scheme != "pbkdf2":
            return False
        iters_i = int(iters)
        # Bound the work an attacker-controlled hash string can demand.
        if not (1 <= iters_i <= _MAX_STORED_ITERS):
            return False
        if len(salt) != 32 or len(hexdk) != 64:
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(),
                                 bytes.fromhex(salt), iters_i)
        return hmac.compare_digest(dk.hex(), hexdk)
    except Exception:
        return False


def _secret() -> bytes:
    """Session-signing key. Fails closed: no fallback to jwt_secret — a
    forgotten AUTH_TOKEN_SECRET must break auth loudly, never silently
    sign tokens with a publicly known default."""
    secret = get_settings().auth_token_secret
    if len(secret) < 16:
        raise RuntimeError(
            "AUTH_TOKEN_SECRET must be set to >=16 random characters when "
            "AUTH_ENABLED=true (generate: python -c \"import secrets; "
            "print(secrets.token_hex(32))\")")
    return secret.encode()


def validate_auth_config() -> None:
    """Startup check — refuse to boot in a half-configured hosted mode."""
    s = get_settings()
    if s.auth_enabled:
        _secret()  # raises RuntimeError on missing/short secret


def _b64e(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def create_session_token(user_id: int) -> str:
    s = get_settings()
    payload = {"sub": user_id,
               "exp": int(time.time()) + s.auth_session_hours * 3600,
               "iat": int(time.time())}
    body = _b64e(json.dumps(payload, separators=(",", ":")).encode())
    sig = _b64e(hmac.new(_secret(), body.encode(), hashlib.sha256).digest())
    return f"{body}.{sig}"


def verify_session_token(token: str) -> int | None:
    """Returns user_id if the token is valid and unexpired, else None."""
    try:
        body, sig = token.rsplit(".", 1)
        expected = _b64e(hmac.new(_secret(), body.encode(),
                                  hashlib.sha256).digest())
        if not hmac.compare_digest(sig, expected):
            return None
        payload = json.loads(_b64d(body))
        if payload.get("exp", 0) < time.time():
            return None
        return int(payload["sub"])
    except Exception:
        return None
