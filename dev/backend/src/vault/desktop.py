"""The Windows app: no terminal, its own window, an icon near the clock, and starting with Windows.

`vault-app.exe` (installed in app/program by update-app.cmd) runs the web app in the background and
opens it in an Edge app window. Closing that window leaves the vault running, so syncs, lookups and
backups go on; Quit in the icon's menu stops it.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import threading
import time
import webbrowser
from contextlib import closing
from importlib import resources
from pathlib import Path

import httpx

PORT = int(os.environ.get("VAULT_PORT", "8765"))
URL = f"http://localhost:{PORT}"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def installed_app() -> bool:
    return os.environ.get("VAULT_DESKTOP") == "1"


# ---------------------------------------------------------------- start with Windows
def startup_link() -> Path:
    return Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Startup/Music Vault.lnk"


def starts_with_windows() -> bool:
    return startup_link().exists()


def set_start_with_windows(on: bool) -> None:
    link = startup_link()
    if not on:
        link.unlink(missing_ok=True)
        return
    exe = Path(sys.prefix) / "Scripts" / "vault-app.exe"
    script = ("$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:VAULT_LINK); $s.TargetPath = $env:VAULT_EXE; "
              "$s.Arguments = '--background'; $s.WorkingDirectory = Split-Path $env:VAULT_EXE; $s.Save()")
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True, timeout=30, creationflags=NO_WINDOW,
                   env={**os.environ, "VAULT_LINK": str(link), "VAULT_EXE": str(exe)})
    if not link.exists():
        raise OSError("Windows didn't save the startup shortcut")


# ---------------------------------------------------------------- window
def open_window() -> None:
    for base in ("PROGRAMFILES(X86)", "PROGRAMFILES"):
        edge = Path(os.environ.get(base, "")) / "Microsoft/Edge/Application/msedge.exe"
        if edge.is_file():
            subprocess.Popen([str(edge), f"--app={URL}"])
            return
    webbrowser.open(URL)


def vault_answers() -> bool:
    try:
        return "authenticated" in httpx.get(f"{URL}/api/auth/status", timeout=2, trust_env=False).json()
    except (httpx.HTTPError, ValueError, TypeError):
        return False


def _tell(message: str) -> None:
    ctypes.windll.user32.MessageBoxW(None, message, "Music Vault", 0x10)


# ---------------------------------------------------------------- the app
def _prepare() -> None:
    """Point at app/data and app/program/web, and write what a terminal would show to a log file."""
    app = Path(sys.prefix).parents[1]
    os.environ.setdefault("VAULT_DB", str(app / "data" / "vault.db"))
    os.environ.setdefault("VAULT_WEB", str(app / "program" / "web"))
    os.environ["VAULT_DESKTOP"] = "1"
    log = Path(os.environ["VAULT_DB"]).parent / "vault.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    if log.exists() and log.stat().st_size > 2_000_000:
        log.replace(log.with_suffix(".old.log"))
    sys.stdout = sys.stderr = log.open("a", encoding="utf-8", buffering=1)


def main() -> None:
    background = "--background" in sys.argv[1:]
    if vault_answers():          # already running: just show it
        if not background:
            open_window()
        return
    _prepare()

    import pystray
    import uvicorn
    from PIL import Image

    server = uvicorn.Server(uvicorn.Config("vault.api.app:app", host="0.0.0.0", port=PORT, access_log=False))
    # uvicorn ends with SystemExit when the port is taken: fine in its thread, noticed just below.
    thread = threading.Thread(target=server.run, name="web")
    thread.start()
    while thread.is_alive() and not server.started:
        time.sleep(0.1)
    if not server.started:
        _tell(f"Music Vault couldn't start. Another program may be using port {PORT}.\n\nDetails: app\\data\\vault.log")
        sys.exit(1)

    def back_up(icon, _item) -> None:
        from . import backup, db
        try:
            backup.create("manual")
            with closing(db.connect()) as conn:
                backup.copy_latest(conn)
            icon.notify("Backup saved.", "Music Vault")
        except Exception as e:  # noqa: BLE001 - tell, whatever went wrong
            icon.notify(f"The backup failed: {e}", "Music Vault")

    def toggle_startup(icon, _item) -> None:
        try:
            set_start_with_windows(not starts_with_windows())
        except (OSError, subprocess.SubprocessError) as e:
            icon.notify(f"Couldn't change it: {e}", "Music Vault")

    with resources.files("vault").joinpath("assets/icon.png").open("rb") as f:
        image = Image.open(f).copy()
    icon = pystray.Icon("music-vault", image, "Music Vault", pystray.Menu(
        pystray.MenuItem("Open Music Vault", lambda: open_window(), default=True),
        pystray.MenuItem("Back up now", back_up),
        pystray.MenuItem("Start with Windows", toggle_startup, checked=lambda _i: starts_with_windows()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit", lambda i: i.stop()),
    ))
    from . import update
    update.on_close = icon.stop
    if not background:
        open_window()
    icon.run()                   # until Quit
    server.should_exit = True
    thread.join(timeout=10)
    os._exit(0)                  # a lookup may be waiting for an answer; what it found is already saved


if __name__ == "__main__":
    main()
