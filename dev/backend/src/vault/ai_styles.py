"""Songs without a style, and styles suggested by AI (Gemini) for the artists MusicBrainz can't place.

What is sent to Google: artist names and up to three of their song titles, nothing else.
Your Gemini API key is yours: you paste it in Settings, it stays in the private database
(or the VAULT_GEMINI_API_KEY variable) and the API never sends it back.

The AI only suggests. You accept (the styles become the artist's 'ai' tags, the lowest source
in decision D7, so MusicBrainz, your sheet or your own edits still win), edit, or reject.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
from collections import Counter
from dataclasses import dataclass, field

import httpx

from . import db, styles
from .normalize import artist_slug

KEY_SETTING = "gemini_api_key"
MODEL_SETTING = "gemini_model"
DEFAULT_MODEL = "gemini-3.1-flash-lite"      # on the free tier
KEY_FORMAT = re.compile(r"[\x21-\x7e]{20,300}")     # Google changes its key formats: any printable, no spaces
MODEL_FORMAT = re.compile(r"[a-z0-9.\-]{3,60}")
URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
MODELS_URL = "https://generativelanguage.googleapis.com/v1beta/models"
BATCH = 25                 # artists per request
INTERVAL = 5.0             # seconds between requests: 12 a minute, under the free tier's 15
MAX_STYLES = 4

REASONS = {
    "not_looked_up": "Not looked up on MusicBrainz yet",
    "no_tags": "On MusicBrainz, but without any style",
    "not_found": "Not found on MusicBrainz",
    "ambiguous": "Several artists with that name on MusicBrainz",
    "no_style": "MusicBrainz tags aren't styles",
    "error": "MusicBrainz lookup failed",
}


def api_key(conn: sqlite3.Connection) -> str | None:
    return os.environ.get("VAULT_GEMINI_API_KEY") or db.get_setting(conn, KEY_SETTING) or None


def check_key(key: str, client: httpx.Client | None = None) -> str | None:
    """Ask Google whether it accepts the key (listing models costs nothing). None if it does,
    otherwise why not. The key goes only to Google, in a header."""
    own = client is None
    client = client or httpx.Client(timeout=20)
    try:
        r = client.get(MODELS_URL, headers={"x-goog-api-key": key}, params={"pageSize": 1})
    except httpx.HTTPError as e:
        return f"Couldn't reach Google to check the key ({e.__class__.__name__})"
    finally:
        if own:
            client.close()
    if r.status_code < 400:
        return None
    try:
        detail = (r.json().get("error") or {}).get("message", "")
    except ValueError:
        detail = ""
    return f"Google refused this key ({r.status_code}){': ' + detail[:200] if detail else ''}"


def model(conn: sqlite3.Connection) -> str:
    return db.get_setting(conn, MODEL_SETTING) or DEFAULT_MODEL


# ---------------------------------------------------------------- songs without a style
def _unstyled(conn: sqlite3.Connection) -> dict[str, dict]:
    """Artists with at least one song without a style: their songs, plays and why."""
    info = dict(conn.execute("SELECT artist_key, status FROM artist_info").fetchall())
    tagged = {r[0] for r in conn.execute("SELECT DISTINCT artist_key FROM artist_tags WHERE source = 'musicbrainz'")}
    out: dict[str, dict] = {}
    for r in conn.execute(
            """SELECT t.track_id, t.artist, t.title, COALESCE(l.is_loved, 0) AS loved,
                      (SELECT COUNT(*) FROM plays p WHERE p.track_id = t.track_id) AS plays
               FROM tracks t LEFT JOIN track_love l USING (track_id)
               WHERE t.primary_style IS NULL
               ORDER BY plays DESC"""):
        key = artist_slug(r["artist"])
        if not key:
            continue
        a = out.get(key)
        if a is None:
            status = info.get(key)
            reason = ("not_looked_up" if status is None else
                      ("no_style" if key in tagged else "no_tags") if status == "found" else status)
            a = out[key] = {"artist_key": key, "names": Counter(), "reason": reason,
                            "songs": 0, "plays": 0, "loved": 0, "titles": []}
        a["names"][r["artist"]] += r["plays"] + 1
        a["songs"] += 1
        a["plays"] += r["plays"]
        a["loved"] += r["loved"]
        if len(a["titles"]) < 3:
            a["titles"].append({"track_id": r["track_id"], "title": r["title"], "plays": r["plays"]})
    for a in out.values():
        a["artist"] = a.pop("names").most_common(1)[0][0]
    return out


def missing(conn: sqlite3.Connection, reason: str | None = None, limit: int = 100, offset: int = 0) -> dict:
    """The Review list: songs without a style grouped by artist, most played first."""
    artists = _unstyled(conn)
    ai = {r["artist_key"]: r for r in conn.execute("SELECT * FROM ai_style_suggestions")}
    totals: dict[str, dict] = {k: {"label": v, "artists": 0, "songs": 0} for k, v in REASONS.items()}
    pending = 0
    for a in artists.values():
        t = totals.setdefault(a["reason"], {"label": a["reason"], "artists": 0, "songs": 0})
        t["artists"] += 1
        t["songs"] += a["songs"]
        s = ai.get(a["artist_key"])
        a["ai"] = ({"styles": json.loads(s["styles_json"]), "not_music": bool(s["not_music"]),
                    "status": s["status"], "model": s["model"]} if s else None)
        pending += bool(s and s["status"] == "pending")
    rows = sorted(artists.values(), key=lambda a: (-(a["plays"] + 20 * a["loved"]), a["artist"].lower()))
    if reason == "ai_pending":
        rows = [a for a in rows if a["ai"] and a["ai"]["status"] == "pending"]
    elif reason:
        rows = [a for a in rows if a["reason"] == reason]
    return {
        "songs": sum(a["songs"] for a in artists.values()), "artists": len(artists),
        "reasons": [{"reason": k, **v} for k, v in totals.items() if v["artists"]],
        "ai_pending": pending, "count": len(rows), "rows": rows[offset:offset + limit],
        "ai": {"key_set": bool(api_key(conn)), "model": model(conn), "job": job_status(),
               "to_ask": len(to_ask(conn))},
    }


def status(conn: sqlite3.Connection) -> dict:
    """For Settings: whether a key is saved (never the key), the model, and what's left to do."""
    pending = conn.execute("SELECT COUNT(*) FROM ai_style_suggestions WHERE status = 'pending'").fetchone()[0]
    accepted = conn.execute("SELECT COUNT(*) FROM ai_style_suggestions WHERE status = 'accepted'").fetchone()[0]
    return {"key_set": bool(api_key(conn)), "key_from_env": bool(os.environ.get("VAULT_GEMINI_API_KEY")),
            "model": model(conn), "default_model": DEFAULT_MODEL, "to_ask": len(to_ask(conn)),
            "pending": pending, "accepted": accepted, "job": job_status()}


# ---------------------------------------------------------------- asking Gemini
def to_ask(conn: sqlite3.Connection) -> list[dict]:
    """Artists still without a style that the AI hasn't been asked about, most played first."""
    asked = {r[0] for r in conn.execute("SELECT artist_key FROM ai_style_suggestions")}
    rows = [a for a in _unstyled(conn).values() if a["artist_key"] not in asked]
    return sorted(rows, key=lambda a: -(a["plays"] + 20 * a["loved"]))


PROMPT = """You label music artists with styles for a personal listening log.
For each artist below (with a few of their song titles), give up to {n} precise music styles,
most fitting first, in English, the way MusicBrainz or Wikipedia name them
(for example "French hip hop", "Pop punk", "Synth-pop", "Metalcore", "Chanson française").
If the name is a YouTube channel that isn't music (comedy sketches, science, gaming, podcasts),
set "not_music": true and give no styles. If you don't know the artist, give no styles: never guess.

Answer with JSON only: a list of {{"id": <number>, "styles": [..], "not_music": <true|false>}}.

Artists:
{artists}"""


def _prompt(batch: list[dict]) -> str:
    lines = [f'{i}. {a["artist"]} — songs: ' + "; ".join(t["title"] for t in a["titles"]) for i, a in enumerate(batch, 1)]
    return PROMPT.format(n=MAX_STYLES, artists="\n".join(lines))


def _parse(text: str, size: int) -> dict[int, tuple[list[str], bool]]:
    out: dict[int, tuple[list[str], bool]] = {}
    for item in json_list(text):
        try:
            i = int(item["id"])
        except (KeyError, TypeError, ValueError):
            continue
        if 1 <= i <= size:
            found = [styles.tidy(str(s))[:40] for s in item.get("styles") or [] if str(s).strip()]
            out[i] = (found[:MAX_STYLES], bool(item.get("not_music")))
    return out


def generate(conn: sqlite3.Connection, prompt: str, client: httpx.Client | None = None) -> str:
    """One Gemini request with your key; returns its text (JSON asked for)."""
    key, name = api_key(conn), model(conn)
    if not key:
        raise RuntimeError("Add your Gemini API key in Settings first")
    own = client is None
    client = client or httpx.Client(timeout=90)
    try:
        r = client.post(URL.format(model=name), headers={"x-goog-api-key": key},
                        json={"contents": [{"parts": [{"text": prompt}]}],
                              "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"}})
    finally:
        if own:
            client.close()
    if r.status_code == 429:
        raise QuotaReached("Gemini's free quota is used up for now; try again later (it resets daily)")
    if r.status_code >= 400:
        detail = (r.json().get("error") or {}).get("message", "") if "json" in r.headers.get("content-type", "") else ""
        raise RuntimeError(f"Gemini answered {r.status_code}: {detail[:200]}")
    return r.json()["candidates"][0]["content"]["parts"][0]["text"]


def json_list(text: str) -> list:
    """Gemini's JSON answer, tolerating ```json fences."""
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-z]*\s*|\s*```$", "", text)
    data = json.loads(text)
    return data if isinstance(data, list) else []


def ask(conn: sqlite3.Connection, batch: list[dict], client: httpx.Client | None = None) -> int:
    """Ask Gemini about one batch of artists and store its suggestions. Returns how many it styled."""
    name = model(conn)
    answers = _parse(generate(conn, _prompt(batch), client), len(batch))
    now = db.utc_now()
    styled = 0
    for i, a in enumerate(batch, 1):
        found, not_music = answers.get(i, ([], False))
        styled += bool(found)
        conn.execute("""INSERT OR REPLACE INTO ai_style_suggestions(artist_key, name, styles_json, not_music, model,
                          status, created_at_utc) VALUES (?, ?, ?, ?, ?, 'pending', ?)""",
                     (a["artist_key"], a["artist"], json.dumps(found, ensure_ascii=False), int(not_music), name, now))
    conn.commit()
    return styled


class QuotaReached(RuntimeError):
    pass


def decide(conn: sqlite3.Connection, artist_key: str, accept: bool, chosen: list[str] | None = None) -> None:
    """Accept (optionally with your own changes) or reject one suggestion."""
    row = conn.execute("SELECT styles_json FROM ai_style_suggestions WHERE artist_key = ?", (artist_key,)).fetchone()
    if row is None:
        raise KeyError(artist_key)
    picked = [s for s in (chosen if chosen is not None else json.loads(row[0])) if s.strip()]
    conn.execute("DELETE FROM artist_tags WHERE artist_key = ? AND source = 'ai'", (artist_key,))
    if accept and picked:
        conn.executemany("INSERT OR IGNORE INTO artist_tags(artist_key, source, tag, weight) VALUES (?, 'ai', ?, 1.0)",
                         [(artist_key, styles.tidy(s)) for s in picked])
    conn.execute("UPDATE ai_style_suggestions SET status = ?, styles_json = ?, decided_at_utc = ? WHERE artist_key = ?",
                 ("accepted" if accept and picked else "rejected", json.dumps(picked, ensure_ascii=False),
                  db.utc_now(), artist_key))
    conn.commit()
    styles.apply(conn, artist_key=artist_key)


def accept_all(conn: sqlite3.Connection) -> int:
    keys = [r[0] for r in conn.execute(
        "SELECT artist_key FROM ai_style_suggestions WHERE status = 'pending' AND styles_json <> '[]' AND not_music = 0")]
    for k in keys:
        decide(conn, k, True)
    return len(keys)


# ---------------------------------------------------------------- background job (web app)
@dataclass
class Job:
    running: bool = False
    total: int = 0
    done: int = 0
    styled: int = 0
    current: str | None = None
    last_error: str | None = None
    stop: threading.Event = field(default_factory=threading.Event, repr=False)

    def as_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if k != "stop"}


_job = Job()
_lock = threading.Lock()


def job_status() -> dict:
    return _job.as_dict()


def run(conn: sqlite3.Connection, job: Job, limit: int | None = None, pause: float = INTERVAL,
        client: httpx.Client | None = None) -> Job:
    todo = to_ask(conn)[:limit]
    job.total, job.running = len(todo), True
    try:
        for start in range(0, len(todo), BATCH):
            if job.stop.is_set():
                break
            batch = todo[start:start + BATCH]
            job.current = batch[0]["artist"]
            try:
                job.styled += ask(conn, batch, client)
            except QuotaReached as e:
                job.last_error = str(e)
                break
            except (httpx.HTTPError, RuntimeError, ValueError, KeyError) as e:
                job.last_error = f"{e.__class__.__name__}: {e}"
                if isinstance(e, RuntimeError) and "API key" in str(e):
                    break
            job.done += len(batch)
            if start + BATCH < len(todo):
                job.stop.wait(pause)
    finally:
        job.running, job.current = False, None
    return job


def start_job() -> bool:
    global _job
    with _lock:
        if _job.running:
            return False
        _job = Job(running=True)
        job = _job

    def work():
        conn = db.connect()
        try:
            run(conn, job)
        except Exception as e:  # noqa: BLE001 - keep the server alive; show what went wrong
            job.last_error = f"{e.__class__.__name__}: {e}"
        finally:
            job.running = False
            conn.close()

    threading.Thread(target=work, name="gemini-styles", daemon=True).start()
    return True


def stop_job() -> None:
    _job.stop.set()
