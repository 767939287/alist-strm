"""Password hashing helpers (bcrypt)."""

from __future__ import annotations

import hashlib
import hmac

import bcrypt

# bcrypt silently truncates beyond 72 bytes, so enforce a clear limit instead.
MAX_PASSWORD_BYTES = 72


def hash_password(password: str) -> str:
    raw = password.encode("utf-8")
    if len(raw) > MAX_PASSWORD_BYTES:
        raise ValueError("password must be at most 72 bytes")
    return bcrypt.hashpw(raw, bcrypt.gensalt()).decode("utf-8")


def _verify_werkzeug(password: str, encoded: str) -> bool:
    """Verify legacy Werkzeug hashes imported from the v6 database."""
    try:
        method, salt, digest = encoded.split("$", 2)
    except ValueError:
        return False
    parts = method.split(":")
    try:
        if parts[0] == "pbkdf2":
            algorithm = parts[1] if len(parts) > 1 else "sha256"
            iterations = int(parts[2]) if len(parts) > 2 else 260000
            computed = hashlib.pbkdf2_hmac(
                algorithm, password.encode("utf-8"), salt.encode("utf-8"), iterations
            ).hex()
        elif parts[0] == "scrypt":
            n, r, p = int(parts[1]), int(parts[2]), int(parts[3])
            computed = hashlib.scrypt(
                password.encode("utf-8"),
                salt=salt.encode("utf-8"),
                n=n,
                r=r,
                p=p,
                dklen=len(digest) // 2,
            ).hex()
        else:
            return False
    except (ValueError, TypeError, IndexError):
        return False
    return hmac.compare_digest(computed, digest)


def needs_rehash(password_hash: str) -> bool:
    return not password_hash.startswith(("$2a$", "$2b$", "$2y$"))


def verify_password(password: str, password_hash: str) -> bool:
    if password_hash.startswith(("pbkdf2:", "scrypt:")):
        return _verify_werkzeug(password, password_hash)
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except (ValueError, TypeError):
        return False
