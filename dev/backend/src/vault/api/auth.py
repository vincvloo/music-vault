"""PIN protection for the LAN web app.

The PIN is stored as a salted scrypt hash. After a correct PIN the browser gets a signed,
long-lived cookie. Changing the PIN invalidates every existing cookie.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
import time

from .. import db

COOKIE = "vault_session"
MAX_AGE = 365 * 24 * 3600


def hash_pin(pin: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.scrypt(pin.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1).hex()
    return f"scrypt${salt}${digest}"


def check_pin(pin: str, stored: str | None) -> bool:
    if not stored:
        return False
    _, salt, digest = stored.split("$")
    candidate = hashlib.scrypt(pin.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1).hex()
    return hmac.compare_digest(candidate, digest)


def _secret(conn: sqlite3.Connection) -> str:
    s = db.get_setting(conn, "session_secret")
    if not s:
        s = secrets.token_hex(32)
        db.set_setting(conn, "session_secret", s)
    return s


def _sign(conn: sqlite3.Connection, issued: str) -> str:
    key = (_secret(conn) + (db.get_setting(conn, "pin_hash") or "")).encode()
    return hmac.new(key, issued.encode(), hashlib.sha256).hexdigest()


def make_token(conn: sqlite3.Connection) -> str:
    issued = str(int(time.time()))
    return f"{issued}.{_sign(conn, issued)}"


def valid_token(conn: sqlite3.Connection, token: str | None) -> bool:
    if not token or "." not in token:
        return False
    issued, sig = token.split(".", 1)
    if not issued.isdigit() or time.time() - int(issued) > MAX_AGE:
        return False
    return hmac.compare_digest(sig, _sign(conn, issued))
