"""Daily YouTube / YouTube Music sync through Google's Data Portability API (decision D11).

Setup (once, by you): a Google Cloud project with the Data Portability API enabled, an OAuth client of
type *Desktop app*, and you as a test user. You paste the client into Settings, then "Connect Google"
signs you in on Google's own page. The vault only keeps a refresh token, in the private database.

Each sync:
  1. portabilityArchive:initiate  (resource myactivity.youtube, from a little before the newest play)
  2. archiveJobs/{id}/portabilityArchiveState until COMPLETE (can take minutes to hours)
  3. download the archive from the signed URLs into data/uploads/portability/
  4. import it with the Takeout parser (same play keys, so nothing is counted twice)

Google allows one export per 24 h with time-based access. While the Google Cloud app stays in
"Testing", consent lasts 7 days: the app then asks you to reconnect.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import threading
import time
import urllib.parse
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

from . import db, listening, pipeline

SCOPE = "https://www.googleapis.com/auth/dataportability.myactivity.youtube"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://dataportability.googleapis.com/v1"
SOURCE = "youtube_portability"
RESOURCE = "myactivity.youtube"

EVERY = timedelta(hours=24)       # Google's limit for time-based access
RETRY_AFTER_ERROR = timedelta(hours=1)
POLL_SECONDS = 30
POLL_MAX = timedelta(hours=6)
OVERLAP = timedelta(days=2)       # export from a bit before the newest play: overlaps are free

K_CLIENT_ID, K_CLIENT_SECRET = "google_client_id", "google_client_secret"
K_REFRESH, K_STATE, K_VERIFIER = "google_refresh_token", "google_oauth_state", "google_oauth_verifier"
K_ACCOUNT, K_JOB, K_PAUSED = "google_vault_account", "google_archive_job", "google_sync_paused"


class GoogleError(Exception):
    pass


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(d: datetime) -> str:
    return d.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse(s: str | None) -> datetime | None:
    return datetime.fromisoformat(s) if s else None


def _del(conn, *keys: str) -> None:
    conn.executemany("DELETE FROM settings WHERE key = ?", [(k,) for k in keys])


# ------------------------------------------------------------------ client & sign-in
def set_client(conn, text: str, secret: str = "") -> None:
    """Accept the downloaded client JSON, or a client ID (+ secret)."""
    text = text.strip()
    if text.startswith("{"):
        try:
            data = json.loads(text)
        except json.JSONDecodeError as e:
            raise GoogleError("That isn't the client JSON file Google gave you") from e
        info = data.get("installed") or data.get("web") or data
        client_id, secret = info.get("client_id", ""), info.get("client_secret", "")
    else:
        client_id = text
    if not client_id.endswith(".apps.googleusercontent.com"):
        raise GoogleError("A client ID ends with .apps.googleusercontent.com")
    db.set_setting(conn, K_CLIENT_ID, client_id)
    if secret.strip():
        db.set_setting(conn, K_CLIENT_SECRET, secret.strip())
    else:
        _del(conn, K_CLIENT_SECRET)
    conn.commit()


def auth_url(conn, redirect_uri: str) -> str:
    client_id = db.get_setting(conn, K_CLIENT_ID)
    if not client_id:
        raise GoogleError("Add your Google OAuth client first")
    state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(48)
    db.set_setting(conn, K_STATE, state)
    db.set_setting(conn, K_VERIFIER, verifier)
    conn.commit()
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": client_id, "redirect_uri": redirect_uri, "response_type": "code", "scope": SCOPE,
        "access_type": "offline", "prompt": "consent", "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256"})


def finish_auth(conn, code: str, state: str, redirect_uri: str, client: httpx.Client | None = None) -> None:
    if not state or state != db.get_setting(conn, K_STATE):
        raise GoogleError("Sign-in expired or came from elsewhere; try Connect again")
    body = {"code": code, "client_id": db.get_setting(conn, K_CLIENT_ID), "redirect_uri": redirect_uri,
            "grant_type": "authorization_code", "code_verifier": db.get_setting(conn, K_VERIFIER)}
    if secret := db.get_setting(conn, K_CLIENT_SECRET):
        body["client_secret"] = secret
    resp = (client or httpx.Client(timeout=30)).post(TOKEN_URL, data=body)
    data = resp.json()
    if resp.status_code != 200 or "refresh_token" not in data:
        raise GoogleError(f"Google refused the sign-in: {data.get('error_description') or data.get('error') or resp.status_code}")
    db.set_setting(conn, K_REFRESH, data["refresh_token"])
    _del(conn, K_STATE, K_VERIFIER)
    expires = data.get("refresh_token_expires_in")      # time-based access: when consent ends
    _source(conn)
    conn.execute("UPDATE sync_sources SET consent_expires_at_utc = ?, last_error = NULL, enabled = 1 "
                 "WHERE source_type = ?", (_iso(_now() + timedelta(seconds=int(expires))) if expires else None, SOURCE))
    conn.commit()


def _source(conn) -> None:
    conn.execute("INSERT OR IGNORE INTO sync_sources(source_type) VALUES (?)", (SOURCE,))


def _fail(conn, message: str, retry: timedelta | None = RETRY_AFTER_ERROR) -> None:
    _source(conn)
    conn.execute("UPDATE sync_sources SET last_error = ?, next_allowed_at_utc = COALESCE(?, next_allowed_at_utc) "
                 "WHERE source_type = ?", (message, _iso(_now() + retry) if retry else None, SOURCE))
    conn.commit()


def access_token(conn, client: httpx.Client) -> str:
    refresh = db.get_setting(conn, K_REFRESH)
    if not refresh:
        raise GoogleError("Not connected to Google")
    body = {"client_id": db.get_setting(conn, K_CLIENT_ID), "refresh_token": refresh, "grant_type": "refresh_token"}
    if secret := db.get_setting(conn, K_CLIENT_SECRET):
        body["client_secret"] = secret
    resp = client.post(TOKEN_URL, data=body)
    data = resp.json()
    if resp.status_code != 200:
        if data.get("error") == "invalid_grant":     # consent expired or was removed
            _del(conn, K_REFRESH, K_JOB)
            _fail(conn, "Google access expired: reconnect to keep syncing", retry=None)
            raise GoogleError("Google access expired: reconnect")
        raise GoogleError(f"Google token error: {data.get('error_description') or data.get('error')}")
    return data["access_token"]


def disconnect(conn, client: httpx.Client | None = None) -> None:
    """Forget the tokens and ask Google to drop the access (authorization:reset)."""
    client = client or httpx.Client(timeout=30)
    try:
        token = access_token(conn, client)
        client.post(f"{API}/authorization:reset", headers={"Authorization": f"Bearer {token}"}, json={})
    except (GoogleError, httpx.HTTPError):
        pass
    _del(conn, K_REFRESH, K_JOB)
    _source(conn)
    conn.execute("UPDATE sync_sources SET consent_expires_at_utc = NULL, last_error = NULL WHERE source_type = ?", (SOURCE,))
    conn.commit()


def release(conn, client: httpx.Client | None = None) -> None:
    """Give the current access back before asking again: Google refuses a second request while one is active
    ("Incremental auth is not allowed"). If Google doesn't confirm, everything stays connected."""
    if not db.get_setting(conn, K_REFRESH):
        return
    if _job.running:
        raise GoogleError("A sync is running: reconnect once it's done")
    client = client or httpx.Client(timeout=30)
    try:
        token = access_token(conn, client)
        resp = client.post(f"{API}/authorization:reset", headers={"Authorization": f"Bearer {token}"}, json={})
    except httpx.HTTPError as e:
        raise GoogleError("Google can't be reached: still connected, try again later") from e
    except GoogleError:
        if not db.get_setting(conn, K_REFRESH):       # already ended on Google's side: nothing to give back
            return
        raise
    if resp.status_code != 200:
        raise GoogleError(f"Google kept the current access ({_api_error(resp)}): still connected")
    _del(conn, K_REFRESH, K_JOB)
    conn.execute("UPDATE sync_sources SET consent_expires_at_utc = NULL WHERE source_type = ?", (SOURCE,))
    conn.commit()


# ------------------------------------------------------------------ sync
@dataclass
class Job:
    running: bool = False
    step: str = ""            # requesting | waiting | downloading | importing
    started_at: str | None = None
    message: str | None = None


_job = Job()
_lock = threading.Lock()


def _api_error(resp: httpx.Response) -> str:
    try:
        err = resp.json().get("error", {})
        return err.get("message") or str(resp.status_code)
    except ValueError:
        return f"HTTP {resp.status_code}"


def _newest_youtube_play(conn) -> datetime | None:
    row = conn.execute("SELECT MAX(played_at_utc) FROM plays WHERE platform IN ('youtube', 'youtube_music')").fetchone()
    return _parse(row[0]) if row and row[0] else None


def sync(conn, client: httpx.Client | None = None, sleep=time.sleep, trigger: str = "manual",
         job: Job | None = None) -> list[pipeline.ImportReport]:
    """One full export → download → import. Raises GoogleError with a readable message."""
    job = job or Job()
    client = client or httpx.Client(timeout=120, follow_redirects=True)
    _source(conn)
    try:
        token = access_token(conn, client)
        auth = {"Authorization": f"Bearer {token}"}
        job_id = db.get_setting(conn, K_JOB)      # an export started before a restart
        if not job_id:
            job.step = "requesting"
            body: dict = {"resources": [RESOURCE]}
            if newest := _newest_youtube_play(conn):
                body["startTime"] = _iso(newest - OVERLAP)
            resp = client.post(f"{API}/portabilityArchive:initiate", headers=auth, json=body)
            if resp.status_code != 200:
                raise GoogleError(f"Google refused the export: {_api_error(resp)}")
            job_id = resp.json()["archiveJobId"]
            db.set_setting(conn, K_JOB, job_id)
            conn.commit()

        job.step = "waiting"
        deadline = _now() + POLL_MAX
        while True:
            resp = client.get(f"{API}/archiveJobs/{job_id}/portabilityArchiveState", headers=auth)
            if resp.status_code == 401:            # token expired during a long wait
                auth = {"Authorization": f"Bearer {access_token(conn, client)}"}
                continue
            if resp.status_code != 200:
                raise GoogleError(f"Couldn't check the export: {_api_error(resp)}")
            state = resp.json()
            if state.get("state") == "COMPLETE":
                break
            if state.get("state") in ("FAILED", "CANCELLED"):
                _del(conn, K_JOB)
                raise GoogleError(f"Google's export {state.get('state', '').lower()}")
            if _now() > deadline:
                raise GoogleError("Google's export is taking very long; the vault will check again later")
            sleep(POLL_SECONDS)

        job.step = "downloading"
        folder = db.db_path().parent / "uploads" / "portability" / _now().strftime("%Y%m%d-%H%M%S")
        folder.mkdir(parents=True, exist_ok=True)
        files: list[Path] = []
        for i, url in enumerate(state.get("urls") or []):
            dest = folder / f"archive-{i + 1}.zip"
            with client.stream("GET", url) as r:      # signed URL: no token needed
                if r.status_code != 200:
                    raise GoogleError(f"Couldn't download the export (HTTP {r.status_code})")
                with dest.open("wb") as f:
                    for chunk in r.iter_bytes():
                        f.write(chunk)
            files.append(dest)

        job.step = "importing"
        account = db.get_setting(conn, K_ACCOUNT) or pipeline.DEFAULT_ACCOUNT
        reports: list[pipeline.ImportReport] = []
        for path in files:
            try:
                reports += [r for _, r in pipeline.import_path(conn, path, account=account, youtube_source=SOURCE,
                                                               trigger="scheduled" if trigger == "auto" else "manual")]
            except pipeline.NothingToImport:
                pass                                  # nothing new in that part of the export
        _del(conn, K_JOB)
        if key := listening.api_key(conn):   # lengths and categories of the new videos
            try:
                pipeline.refresh_youtube(conn, key)   # also sorts Review by YouTube category
            except httpx.HTTPError:
                pass                          # not worth failing the sync; the next one retries
        newest = _newest_youtube_play(conn)
        conn.execute("""UPDATE sync_sources SET last_success_at_utc = ?, next_allowed_at_utc = ?, last_error = NULL,
                          last_event_at_utc = COALESCE(?, last_event_at_utc) WHERE source_type = ?""",
                     (db.utc_now(), _iso(_now() + EVERY), _iso(newest) if newest else None, SOURCE))
        conn.commit()
        return reports
    except GoogleError as e:
        if db.get_setting(conn, K_REFRESH):       # (an expired consent was already recorded)
            _fail(conn, str(e))
        raise
    except httpx.HTTPError as e:
        _fail(conn, f"Network problem talking to Google: {e.__class__.__name__}")
        raise GoogleError("Network problem talking to Google") from e


def start(trigger: str = "manual") -> bool:
    """Run a sync in a background thread (it can wait a long time for Google). False if one runs."""
    global _job
    with _lock:
        if _job.running:
            return False
        _job = Job(running=True, started_at=db.utc_now())
        job = _job

    def work():
        conn = db.connect()
        try:
            reports = sync(conn, trigger=trigger, job=job)
            plays = sum(r.plays_added for r in reports)
            job.message = f"Synced: {plays} new plays" if plays else "Synced: nothing new since last time"
        except GoogleError as e:
            job.message = str(e)
        except Exception as e:  # noqa: BLE001 - keep the server alive, show what happened
            job.message = f"{e.__class__.__name__}: {e}"
            _fail(conn, job.message)
        finally:
            job.running, job.step = False, ""
            conn.close()

    threading.Thread(target=work, name="google-sync", daemon=True).start()
    return True


def due(conn) -> bool:
    """Connected, not paused, and Google's 24 h window has passed (or an export is pending)."""
    if not db.get_setting(conn, K_REFRESH) or db.get_setting(conn, K_PAUSED) == "1":
        return False
    if db.get_setting(conn, K_JOB):
        return True
    row = conn.execute("SELECT next_allowed_at_utc FROM sync_sources WHERE source_type = ?", (SOURCE,)).fetchone()
    nxt = _parse(row[0]) if row else None
    return nxt is None or _now() >= nxt


def scheduler(stop: threading.Event, every_seconds: int = 600, first_delay: int = 30) -> None:
    """Checks every 10 minutes while the vault runs; starts a sync when one is due."""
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
    expires = _parse(row["consent_expires_at_utc"])
    return {
        "client_set": bool(db.get_setting(conn, K_CLIENT_ID)),
        "connected": bool(db.get_setting(conn, K_REFRESH)),
        "paused": db.get_setting(conn, K_PAUSED) == "1",
        "account": db.get_setting(conn, K_ACCOUNT) or pipeline.DEFAULT_ACCOUNT,
        "consent_expires_at": row["consent_expires_at_utc"],
        "consent_days_left": max(0, (expires - _now()).days) if expires else None,
        "last_success_at": row["last_success_at_utc"],
        "next_allowed_at": row["next_allowed_at_utc"],
        "last_error": row["last_error"],
        "export_pending": bool(db.get_setting(conn, K_JOB)),
        "job": _job.__dict__.copy(),
    }
