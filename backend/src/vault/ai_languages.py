"""The language each song is sung in, for playlists by language.

Your Excel sheet's language tags (and your own) come first and are never overwritten. For the
other songs, Gemini (your key, see ai_styles) gets "artist — title", 100 songs a request, and
answers the main language sung, or Instrumental. The answer is stored as a language tag with
source 'ai', so it shows on the song's page and you can tell where it came from.
"""

from __future__ import annotations

import sqlite3
import threading
from dataclasses import dataclass, field

import httpx

from . import ai_styles, db
from .ai_styles import QuotaReached

BATCH = 100
INTERVAL = ai_styles.INTERVAL
INSTRUMENTAL = "Instrumental"

PROMPT = """For each song below ("artist — title"), give the main language its lyrics are sung in,
as an English language name ("English", "French", "German", "Japanese", "Spanish"...).
Use "Instrumental" for songs without lyrics. If you don't know the song and can't tell from the
artist and title, answer null: never guess.

Answer with JSON only: a list of {{"id": <number>, "language": "<name>" or null}}.

Songs:
{songs}"""


def _name(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    v = " ".join(value.split()).strip(" .")
    if not v or v.lower() in ("null", "none", "unknown", "n/a"):
        return None
    return v[:1].upper() + v[1:40]


def to_detect(conn: sqlite3.Connection) -> list[dict]:
    """Songs you played or love, without a language and not asked yet, most played first."""
    return [dict(r) for r in conn.execute(
        """SELECT t.track_id, t.artist, t.title, COUNT(p.play_id) AS plays
           FROM tracks t
           LEFT JOIN plays p USING (track_id)
           LEFT JOIN track_love l USING (track_id)
           WHERE NOT EXISTS (SELECT 1 FROM track_tags g WHERE g.track_id = t.track_id AND g.kind = 'language')
             AND NOT EXISTS (SELECT 1 FROM language_checks c WHERE c.track_id = t.track_id)
           GROUP BY t.track_id
           HAVING plays > 0 OR MAX(COALESCE(l.is_loved, 0)) = 1
           ORDER BY plays DESC, t.artist, t.title""")]


def ask(conn: sqlite3.Connection, batch: list[dict], client: httpx.Client | None = None) -> int:
    """Ask Gemini about one batch of songs; store what it knows. Returns how many got a language."""
    lines = "\n".join(f'{i}. {s["artist"]} — {s["title"]}' for i, s in enumerate(batch, 1))
    answer = ai_styles.json_list(ai_styles.generate(conn, PROMPT.format(songs=lines), client))
    found: dict[int, str] = {}
    for item in answer:
        try:
            i = int(item["id"])
        except (KeyError, TypeError, ValueError):
            continue
        name = _name(item.get("language"))
        if name and 1 <= i <= len(batch):
            found[i] = name
    now, model = db.utc_now(), ai_styles.model(conn)
    for i, s in enumerate(batch, 1):
        lang = found.get(i)
        conn.execute("INSERT OR REPLACE INTO language_checks(track_id, language, model, checked_at_utc) VALUES (?, ?, ?, ?)",
                     (s["track_id"], lang, model, now))
        if lang:
            conn.execute("INSERT OR IGNORE INTO track_tags(track_id, kind, value, source) VALUES (?, 'language', ?, 'ai')",
                         (s["track_id"], lang))
    conn.commit()
    return len(found)


def status(conn: sqlite3.Connection) -> dict:
    by_source = dict(conn.execute(
        """SELECT source, COUNT(DISTINCT track_id) FROM track_tags WHERE kind = 'language' GROUP BY source""").fetchall())
    unknown = conn.execute("SELECT COUNT(*) FROM language_checks WHERE language IS NULL").fetchone()[0]
    left = len(to_detect(conn))
    return {"songs_with_language": sum(by_source.values()), "by_source": by_source, "unknown": unknown,
            "to_detect": left, "requests": -(-left // BATCH), "key_set": bool(ai_styles.api_key(conn)),
            "job": job_status()}


# ---------------------------------------------------------------- background job (web app)
@dataclass
class Job:
    running: bool = False
    total: int = 0
    done: int = 0
    found: int = 0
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
    todo = to_detect(conn)[:limit]
    job.total, job.running = len(todo), True
    try:
        for start in range(0, len(todo), BATCH):
            if job.stop.is_set():
                break
            batch = todo[start:start + BATCH]
            try:
                job.found += ask(conn, batch, client)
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
        job.running = False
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

    threading.Thread(target=work, name="gemini-languages", daemon=True).start()
    return True


def stop_job() -> None:
    _job.stop.set()
