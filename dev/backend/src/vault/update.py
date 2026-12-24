"""Updating the installed app from the code in dev/, with one button.

The app starts scripts/update-app.ps1 and stays usable while that tests and builds the code. The script
says where it is in app/data/update.json. At "closing" the app quits by itself; the script then replaces
app/program and starts the app again: the new version, or the one before if installing failed.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

FINAL = {"done", "failed", "idle"}
STALE_SECONDS = 15 * 60          # nothing said for this long: it was stopped half-way
SOURCES = ("backend/src", "backend/uv.lock", "frontend/src", "frontend/public", "frontend/index.html", "frontend/package-lock.json")

on_close: Callable[[], None] | None = None      # set by desktop.py: how to quit the app
_process: subprocess.Popen | None = None
_lock = threading.Lock()


def app_folder() -> Path:
    return Path(sys.prefix).parents[1]


def _read(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}


def _script(app: Path) -> Path | None:
    """The updater, in the dev folder this app was installed from."""
    dev = _read(app / "program" / "installed.json").get("dev")
    script = Path(dev) / "scripts" / "update-app.ps1" if dev else None
    return script if script and script.is_file() else None


def _changed_at(dev: Path) -> float:
    files = (f for s in SOURCES for f in ([dev / s] if (dev / s).is_file() else (dev / s).rglob("*")))
    return max((f.stat().st_mtime for f in files if f.is_file() and "__pycache__" not in f.parts), default=0)


def status() -> dict:
    app = app_folder()
    script = _script(app)
    file = app / "data" / "update.json"
    said = _read(file)
    state, message = said.get("state", "idle"), said.get("message", "")
    if state not in FINAL:
        stopped = _process.poll() is not None if _process else time.time() - file.stat().st_mtime > STALE_SECONDS
        if stopped:
            state, message = "failed", "The update stopped half-way. Try again."
    installed = _read(app / "program" / "installed.json").get("at", 0)
    return {"can_update": script is not None, "running": state not in FINAL, "state": state, "message": message,
            "installed_at": installed, "available": bool(script and _changed_at(script.parents[1]) > installed)}


def _environment() -> dict[str, str]:
    """This app's own settings must not reach the tests, nor its Python the build."""
    return {k: v for k, v in os.environ.items()
            if not k.upper().startswith(("PYTHON", "__PYVENV", "VIRTUAL_ENV")) and (not k.startswith("VAULT_") or k == "VAULT_PORT")}


def _watch(process: subprocess.Popen, file: Path) -> None:
    while process.poll() is None:
        if _read(file).get("state") == "closing":
            if on_close:
                on_close()
            return
        time.sleep(0.5)


def start() -> None:
    global _process
    with _lock:
        now = status()
        if not now["can_update"]:
            raise FileNotFoundError("The dev folder this app was installed from isn't there")
        if now["running"]:
            return
        app = app_folder()
        file = app / "data" / "update.json"
        file.write_text(json.dumps({"state": "testing", "message": ""}), encoding="utf-8")
        with (app / "data" / "update.log").open("w", encoding="utf-8") as log:
            _process = subprocess.Popen(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(_script(app)), "-App", str(app), "-Restart"],
                stdin=subprocess.DEVNULL, stdout=log, stderr=log, cwd=app, env=_environment(),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        threading.Thread(target=_watch, args=(_process, file), daemon=True, name="update").start()
