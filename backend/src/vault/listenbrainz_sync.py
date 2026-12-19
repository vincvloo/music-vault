"""Hourly Spotify sync through ListenBrainz (docs/data-sources-and-sync.md).

ListenBrainz reads your Spotify plays with its own Spotify app (works with a Free account) and
keeps them, so plays made while the PC was off are caught up. Listens are public on
ListenBrainz, so reading them needs only the user name: no token is stored.
"""

from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import httpx

from . import db, listening, pipeline
from .parsers import listenbrainz as parser

API = "https://api.listenbrainz.org/1"
SOURCE = parser.SOURCE
USER_AGENT = "MusicVault/0.1 ( https://github.com/vincvloo/music-vault )"
EVERY = timedelta(hours=1)
RETRY_AFTER_ERROR = timedelta(hours=1)
OVERLAP = timedelta(days=1)      # ListenBrainz may add a play some time after it happened
PAGE = 1000                      # the API's maximum
MAX_PAGES = 500
USER_NAME = re.compile(r"[\w.\- ]{1,64}")

K_USER, K_ACCOUNT, K_PAUSED = "listenbrainz_user", "listenbrainz_account", "listenbrainz_paused"


class ListenBrainzError(Exception):
    pass


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(d: datetime) -> str:
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def _source(conn) -> None:
    conn.execute("INSERT OR IGNORE INTO sync_sources(source_type) VALUES (?)", (SOURCE,))
    conn.commit()


def _fail(conn, message: str) -> None:
    _source(conn)
    conn.execute("UPDATE sync_sources SET last_error = ?, next_allowed_at_utc = ? WHERE source_type = ?",
                 (message, _iso(_now() + RETRY_AFTER_ERROR), SOURCE))
    conn.commit()


def clean_user(text: str) -> str:
    """Accepts a user name or a profile link (listenbrainz.org/user/<name>/)."""
    text = (text or "").strip()
    if m := re.search(r"listenbrainz\.org/user/([^/?#]+)", text):
        text = m.group(1)
    text = text.strip("/ ")
    if not USER_NAME.fullmatch(text):
        raise ValueError("That doesn't look like a ListenBrainz user name")
    return text


def _get(client: httpx.Client, path: str, params: dict | None = None, sleep=time.sleep) -> dict:
    for _ in range(5):
        resp = client.get(f"{API}{path}", params=params, headers={"User-Agent": USER_AGENT})
        if resp.status_code == 429:      # rate limited: wait as long as asked
            sleep(min(60, int(resp.headers.get("X-RateLimit-Reset-In", "5") or 5) + 1))
            continue
        if resp.status_code == 404:
            raise ListenBrainzError("ListenBrainz doesn't know this user name")
        if resp.status_code != 200:
            raise ListenBrainzError(f"ListenBrainz error {resp.status_code}")
        return resp.json()
    raise ListenBrainzError("ListenBrainz kept asking to slow down: will try again later")


def set_user(conn, text: str, client: httpx.Client | None = None) -> str:
    """Check the user exists, then save it. Empty text removes it."""
    if not (text or "").strip():
        for key in (K_USER,):
            conn.execute("DELETE FROM settings WHERE key = ?", (key,))
        conn.commit()
        return ""
    name = clean_user(text)
    own = client is None
    client = client or httpx.Client(timeout=30)
    try:
        _get(client, f"/user/{name}/listen-count")
    except httpx.HTTPError as e:
        raise ListenBrainzError(f"Couldn't reach ListenBrainz: {e.__class__.__name__}") from e
    finally:
        if own:
            client.close()
    db.set_setting(conn, K_USER, name)
    _source(conn)
    conn.execute("UPDATE sync_sources SET last_error = NULL, next_allowed_at_utc = NULL, enabled = 1 WHERE source_type = ?",
                 (SOURCE,))
    conn.commit()
    return name


def account(conn) -> str:
    """Where the plays go: your choice, else the account with the most plays (your main one)."""
    if chosen := db.get_setting(conn, K_ACCOUNT):
        return chosen
    row = conn.execute("SELECT account FROM plays GROUP BY account ORDER BY COUNT(*) DESC LIMIT 1").fetchone()
    return row[0] if row else pipeline.DEFAULT_ACCOUNT


def _newest(conn) -> int | None:
    row = conn.execute(
        "SELECT MAX(json_extract(payload_json, '$.listened_at')) FROM staging_raw WHERE source_type = ?",
        (SOURCE,)).fetchone()
    return int(row[0]) if row and row[0] else None


def fetch_listens(client: httpx.Client, user: str, since: int | None, sleep=time.sleep) -> list[dict]:
    """Every listen after `since` (Unix seconds), newest first, page by page."""
    out: list[dict] = []
    max_ts = None
    for _ in range(MAX_PAGES):
        params: dict = {"count": PAGE}
        if since is not None:
            params["min_ts"] = since
        if max_ts is not None:
            params["max_ts"] = max_ts
        listens = _get(client, f"/user/{user}/listens", params, sleep)["payload"]["listens"]
        if not listens:
            break
        out.extend(listens)
        oldest = min(int(x["listened_at"]) for x in listens)
        if len(listens) < PAGE or (max_ts is not None and oldest >= max_ts):
            break
        max_ts = oldest
    return out


def sync(conn, client: httpx.Client | None = None, trigger: str = "manual", sleep=time.sleep) -> pipeline.ImportReport:
    user = db.get_setting(conn, K_USER)
    if not user:
        raise ListenBrainzError("Add your ListenBrainz user name first")
    _source(conn)
    own = client is None
    client = client or httpx.Client(timeout=60)
    try:
        newest = _newest(conn)
        since = newest - int(OVERLAP.total_seconds()) if newest else None
        try:
            listens = fetch_listens(client, user, since, sleep)
        except httpx.HTTPError as e:
            raise ListenBrainzError(f"Couldn't reach ListenBrainz: {e.__class__.__name__}") from e
        records = list(parser.parse_listens(listens))
        report = pipeline.import_plays(conn, records, SOURCE, trigger=trigger, account=account(conn))
        if skipped := len(listens) - len(records):
            report.notes.append(f"{skipped} listens from other services than Spotify were skipped")
        if report.plays_added:
            listening.estimate(conn)
        conn.execute("UPDATE sync_sources SET last_success_at_utc = ?, next_allowed_at_utc = ?, last_error = NULL "
                     "WHERE source_type = ?", (db.utc_now(), _iso(_now() + EVERY), SOURCE))
        conn.commit()
        return report
    except ListenBrainzError as e:
        _fail(conn, str(e))
        raise
    finally:
        if own:
            client.close()


@dataclass
class Job:
    running: bool = False
    started_at: str | None = None
    message: str | None = None


_job = Job()
_lock = threading.Lock()


def job() -> Job:
    return _job


def start(trigger: str = "manual") -> bool:
    """Run a sync in the background. False if one is already running."""
    global _job
    with _lock:
        if _job.running:
            return False
        _job = Job(running=True, started_at=db.utc_now())
        current = _job

    def work():
        conn = db.connect()
        try:
            r = sync(conn, trigger=trigger)
            current.message = (f"Synced: {r.plays_added} new Spotify plays" if r.plays_added
                               else "Synced: nothing new since last time")
        except ListenBrainzError as e:
            current.message = str(e)
        except Exception as e:  # noqa: BLE001 - keep the server alive, show what happened
            current.message = f"{e.__class__.__name__}: {e}"
            _fail(conn, current.message)
        finally:
            current.running = False
            conn.close()

    threading.Thread(target=work, name="listenbrainz-sync", daemon=True).start()
    return True


def due(conn) -> bool:
    if not db.get_setting(conn, K_USER) or db.get_setting(conn, K_PAUSED) == "1":
        return False
    row = conn.execute("SELECT next_allowed_at_utc FROM sync_sources WHERE source_type = ?", (SOURCE,)).fetchone()
    nxt = db.from_iso(row[0]) if row and row[0] else None
    return nxt is None or _now() >= nxt


def scheduler(stop: threading.Event, every_seconds: int = 300, first_delay: int = 20) -> None:
    """Checks every 5 minutes while the vault runs; syncs once an hour."""
    if stop.wait(first_delay):
        return
    while True:
        try:
            conn = db.connect()
            try:
                if due(conn):
                    start("auto")
            finally:
                conn.close()
        except Exception:  # noqa: BLE001, S110 - a scheduler tick must never kill the server
            pass
        if stop.wait(every_seconds):
            return


def status(conn) -> dict:
    _source(conn)
    row = conn.execute("SELECT * FROM sync_sources WHERE source_type = ?", (SOURCE,)).fetchone()
    plays = conn.execute("SELECT COUNT(*), MAX(played_at_utc) FROM plays WHERE source_type = ?", (SOURCE,)).fetchone()
    return {
        "user": db.get_setting(conn, K_USER),
        "paused": db.get_setting(conn, K_PAUSED) == "1",
        "account": account(conn),
        "last_success_at": row["last_success_at_utc"],
        "next_allowed_at": row["next_allowed_at_utc"],
        "last_error": row["last_error"],
        "plays": plays[0],
        "last_play_at": plays[1],
        "job": {"running": _job.running, "started_at": _job.started_at, "message": _job.message},
    }
