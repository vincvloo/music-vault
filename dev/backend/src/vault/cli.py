"""`vault` command line."""

from __future__ import annotations

import getpass
import sys
from pathlib import Path

import typer

from . import db, enrich, listening, metrics, pipeline, proposals

# Windows consoles default to cp1252; titles contain any Unicode.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

app = typer.Typer(help="Music Vault — personal music intelligence & memory vault.", no_args_is_help=True)


@app.command()
def init() -> None:
    """Create (or migrate) the database."""
    conn = db.connect()
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    typer.echo(f"Database ready at {db.db_path()} (schema v{version})")


@app.command("import")
def import_(path: Path = typer.Argument(..., exists=True, help="File, folder or .zip export"),
            account: str = typer.Option("Main", help="Account the export comes from, e.g. 'Old Google'")) -> None:
    """Import Spotify / YouTube Takeout exports or the legacy Excel sheet."""
    conn = db.connect()
    try:
        results = pipeline.import_path(conn, path, account=account)
    except pipeline.NothingToImport as e:
        typer.secho(str(e), fg="yellow")
        raise typer.Exit(1) from e
    for name, r in results:
        typer.secho(f"\n{name}  [{r.source_type}]", bold=True)
        typer.echo(f"  records read       {r.records_in}")
        if r.source_type == "excel_legacy":
            typer.echo(f"  loved              {r.loved}")
        else:
            typer.echo(f"  plays added        {r.plays_added}")
            typer.echo(f"  duplicates merged  {r.duplicates_skipped}")
            typer.echo(f"  non-music (review) {r.non_music}")
            typer.echo(f"  range              {r.first_play} → {r.last_play}")
        typer.echo(f"  already imported   {r.already_imported}")
        typer.echo(f"  to review          {r.review}")
        for note in r.notes:
            typer.secho(f"  ! {note}", fg="yellow")


@app.command()
def stats(scope: str = typer.Option("all", help="all | love")) -> None:
    """Print an overview of the vault."""
    conn = db.connect()
    f = metrics.Filters(scope=scope)
    o = metrics.overview(conn, f)
    r = metrics.ratios(conn, f)
    typer.secho("Overview", bold=True)
    typer.echo(f"  plays {o['plays']}  ·  hours {o['hours']} (from {o['plays_with_duration']} plays with a duration)")
    typer.echo(f"  tracks {o['unique_tracks']}  ·  artists {o['unique_artists']}")
    typer.echo(f"  loved tracks {r['loved_tracks']}  ·  love-to-play {r['love_to_play_pct']}%"
               f"  ·  memory coverage {r['memory_coverage_pct']}%")
    typer.secho("\nTop tracks", bold=True)
    for t in o["top_tracks"]:
        typer.echo(f"  {t['plays']:>5}  {'♥ ' if t['loved'] else '  '}{t['artist']} — {t['title']}")
    typer.secho("\nTop artists", bold=True)
    for a in o["top_artists"]:
        typer.echo(f"  {a['plays']:>5}  {a['artist']}")
    pend = proposals.pending(conn, 10)
    typer.secho(f"\nLove proposals ({len(pend)} shown)", bold=True)
    for p in pend:
        typer.echo(f"  {p['artist']} — {p['title']}  ({p['reason']})")
    n_review = conn.execute(
        "SELECT COUNT(*) FROM staging_raw WHERE processing_status = 'ambiguous_review'").fetchone()[0]
    n_music = conn.execute(
        "SELECT COUNT(*) FROM staging_raw WHERE processing_status = 'non_music_candidate'").fetchone()[0]
    typer.echo(f"\nReview queue: {n_review} matches · {n_music} possible non-music YouTube videos")


@app.command()
def review() -> None:
    """Resolve uncertain matches in the terminal."""
    conn = db.connect()
    items = pipeline.review_items(conn)
    if not items:
        typer.echo("Nothing to review.")
    for it in items:
        typer.secho(f"\n[{it['source_type']}] {it['raw_text']}", bold=True)
        if it["source_type"] == "excel_legacy" and not it["candidate"]:
            typer.echo("  Couldn't split into artist and title.")
            artist = typer.prompt("  Artist (empty = skip)", default="", show_default=False)
            if not artist:
                continue
            title = typer.prompt("  Title")
            pipeline.resolve_review(conn, it["staging_id"], "fix", artist, title)
            continue
        t, c = it["track"], it["candidate"]
        typer.echo(f"  new:       {t['artist']} — {t['title']}" if t else "  new: ?")
        typer.echo(f"  existing:  {c['artist']} — {c['title']}" if c else "  existing: ?")
        choice = typer.prompt("  [s]ame / [d]ifferent / [i]gnore / [q]uit", default="d")
        if choice == "q":
            break
        action = {"s": "same", "d": "different", "i": "ignore"}.get(choice)
        if action:
            pipeline.resolve_review(conn, it["staging_id"], action)


@app.command("set-pin")
def set_pin() -> None:
    """Set the PIN asked by the web app."""
    from .api.auth import hash_pin

    pin = getpass.getpass("New PIN (4+ digits): ")
    if len(pin) < 4:
        raise typer.BadParameter("PIN must be at least 4 characters")
    if getpass.getpass("Repeat: ") != pin:
        raise typer.BadParameter("PINs don't match")
    conn = db.connect()
    db.set_setting(conn, "pin_hash", hash_pin(pin))
    typer.echo("PIN saved. Devices that already entered the old PIN must enter the new one.")


@app.command()
def timezone(name: str = typer.Argument(..., help="IANA name, e.g. Europe/Paris")) -> None:
    """Set the display timezone used for heatmaps and months."""
    from zoneinfo import ZoneInfo

    ZoneInfo(name)
    db.set_setting(db.connect(), "display_timezone", name)
    typer.echo(f"Display timezone set to {name}")


@app.command("durations")
def durations() -> None:
    """Fetch YouTube video lengths (needs your API key) and re-estimate listening time."""
    conn = db.connect()
    key = listening.api_key(conn)
    if key:
        rep, sort = pipeline.refresh_youtube(conn, key)
        typer.echo(f"Looked up {rep.requested} videos in {rep.calls} calls: "
                   f"{rep.fetched} lengths, {rep.unavailable} private/deleted/live")
        typer.echo(f"Review sorted by YouTube category: {sort.music} imported as Music, "
                   f"{sort.ignored} set aside as non-music")
        if rep.error:
            typer.secho(rep.error, fg="yellow")
    else:
        typer.secho("No YouTube API key (Settings page or VAULT_YOUTUBE_API_KEY): "
                    "estimating with a typical song length.", fg="yellow")
    listening.estimate(conn)
    st = listening.status(conn)
    typer.echo(f"{st['plays_estimated']} YouTube plays estimated: {st['hours_estimated']} hours")


@app.command("credits")
def credits_cmd() -> None:
    """Find featured artists in plays already imported, and give collaboration tracks
    ("A x B") their main artist, merging them into the same song when it exists."""
    from . import credits
    conn = db.connect()
    added = credits.backfill(conn, pipeline._reparse)
    fixed = credits.fix_collaborations(conn)
    typer.echo(f"{added} featured artists found; collaborations: {fixed['merged']} merged into the same song, "
               f"{fixed['renamed']} renamed to their main artist")


@app.command("enrich")
def enrich_cmd(limit: int = typer.Option(None, help="Stop after this many artists"),
               retry: bool = typer.Option(False, help="Also retry artists MusicBrainz didn't know")) -> None:
    """Look up each artist's style and country on MusicBrainz (about 1 artist per second; Ctrl+C to stop,
    the next run continues)."""
    conn = db.connect()
    p = enrich.Progress()

    def step(p: enrich.Progress) -> None:
        if p.done % 10 == 0 or p.done == p.total:
            typer.echo(f"  {p.done}/{p.total} · found {p.found} · unknown {p.not_found} · "
                       f"unsure {p.ambiguous} · errors {p.errors}")

    typer.echo("Looking up artists on MusicBrainz…")
    try:
        enrich.run(conn, p, limit=limit, retry_not_found=retry, on_step=step)
    except KeyboardInterrupt:
        typer.echo("Stopped; run it again to continue.")
    s = enrich.summary(conn)
    typer.echo(f"Tracks by style source: {s['tracks_by_source']} · artists left: {s['artists_left']}")


@app.command("backup")
def backup_cmd() -> None:
    """Back up the database now (the running vault also does it every day)."""
    from . import backup

    path = backup.create("manual")
    conn = db.connect()
    backup.copy_latest(conn)
    typer.echo(f"Saved {path} ({path.stat().st_size / 1e6:.1f} MB)")
    for error in backup.status(conn)["errors"]:
        typer.secho(error, fg="yellow")


@app.command("restore")
def restore_cmd(name: str = typer.Argument(None, help="Backup file name; leave out to list them")) -> None:
    """Go back to a backup. Stop the running vault first."""
    from . import backup

    if not name:
        for b in backup.status(db.connect())["backups"]:
            typer.echo(f"{b['name']}  {b['bytes'] / 1e6:.1f} MB")
        return
    typer.confirm("Replace everything in the vault with this backup? (today's content is backed up first)", abort=True)
    try:
        safety = backup.restore(name)
    except backup.BackupError as e:
        typer.secho(str(e), fg="red")
        raise typer.Exit(1) from e
    typer.echo(f"Restored. What you had before: {safety.name}")


@app.command()
def serve(host: str = "0.0.0.0", port: int = 8765,
          open_browser: bool = typer.Option(False, "--open", help="Open the browser; if the vault already runs, only that")) -> None:
    """Start the web app (PC: http://localhost:8765, phone: http://<pc-ip>:8765)."""
    import socket
    import threading
    import time
    import webbrowser

    import uvicorn

    def answers() -> bool:
        try:
            socket.create_connection(("127.0.0.1", port), timeout=1).close()
            return True
        except OSError:
            return False

    if answers():
        typer.echo(f"Already running at http://localhost:{port}")
        if open_browser:
            webbrowser.open(f"http://localhost:{port}")
        return
    if open_browser:
        def open_when_ready() -> None:
            for _ in range(120):
                if answers():
                    webbrowser.open(f"http://localhost:{port}")
                    return
                time.sleep(0.5)
        threading.Thread(target=open_when_ready, daemon=True).start()

    conn = db.connect()
    if not db.get_setting(conn, "pin_hash"):
        # The PC itself never needs the PIN; only other devices on the Wi-Fi do.
        typer.secho("No PIN set: the vault works on this PC, but your phone can't sign in "
                    "until you choose one in Settings → Phone.", fg="yellow")
    try:
        ip = socket.gethostbyname(socket.gethostname())
        typer.echo(f"Phone on the same Wi-Fi: http://{ip}:{port}")
    except OSError:
        pass
    uvicorn.run("vault.api.app:app", host=host, port=port)


if __name__ == "__main__":
    app()
