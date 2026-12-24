"""Which devices may open the vault. The PC always may. A phone or tablet is added by scanning the QR code
in Settings → Phone: it holds a random code, valid for a few minutes and shown on the PC only. The
device then keeps a signed, long-lived cookie.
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
CODE_SECONDS = 600
_codes: dict[str, float] = {}          # code -> when it stops working; forgotten when the vault stops


def pairing_code() -> str:
    """A code with at least half its time left."""
    now = time.monotonic()
    for code, end in list(_codes.items()):
        if end < now:
            _codes.pop(code, None)
    for code, end in _codes.items():
        if end - now > CODE_SECONDS / 2:
            return code
    code = secrets.token_urlsafe(24)
    _codes[code] = now + CODE_SECONDS
    return code


def check_code(code: str) -> bool:
    now = time.monotonic()
    return any(end >= now and hmac.compare_digest(code.encode(), known.encode()) for known, end in list(_codes.items()))


def _secret(conn: sqlite3.Connection) -> str:
    s = db.get_setting(conn, "session_secret")
    if not s:
        s = secrets.token_hex(32)
        db.set_setting(conn, "session_secret", s)
    return s


def remove_devices(conn: sqlite3.Connection) -> None:
    """Every device has to be added again."""
    _codes.clear()
    db.set_setting(conn, "session_secret", secrets.token_hex(32))


def _sign(conn: sqlite3.Connection, issued: str) -> str:
    return hmac.new(_secret(conn).encode(), issued.encode(), hashlib.sha256).hexdigest()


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
