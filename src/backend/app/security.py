"""Password hashing and token helpers (stdlib only)."""

import hashlib
import hmac
import secrets

_N, _R, _P = 2**15, 8, 1
_MAXMEM = 64 * 1024 * 1024


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, maxmem=_MAXMEM)
    return f"scrypt${_N}${_R}${_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, expected = stored.split("$")
        if scheme != "scrypt":
            return False
        digest = hashlib.scrypt(
            password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), maxmem=_MAXMEM
        )
        return hmac.compare_digest(digest, bytes.fromhex(expected))
    except ValueError:
        return False


# Verified against when the username is unknown so login timing doesn't reveal valid usernames.
DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


def new_token() -> str:
    return secrets.token_urlsafe(32)


API_KEY_PREFIX = "sr_"


def new_api_key() -> str:
    return API_KEY_PREFIX + new_token()


def hash_token(token: str) -> str:
    """Only the hash of a session token or API key is stored, so a leaked database can't be replayed."""
    return hashlib.sha256(token.encode()).hexdigest()
