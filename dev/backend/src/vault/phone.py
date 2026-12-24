"""What your phone needs to open the vault: its addresses, a QR code, and Tailscale when it's installed
(a private network between your own devices, which also gives the HTTPS address Android needs to
install the app)."""

from __future__ import annotations

import io
import json
import os
import shutil
import socket
import subprocess
from pathlib import Path

import segno

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def wifi_address() -> str | None:
    """This PC's address on the network it uses (not Docker's or WSL's). Sends nothing."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            ip = s.getsockname()[0]
        except OSError:
            return None
    return None if ip.startswith(("127.", "0.")) else ip


def _tailscale(*args: str) -> dict | None:
    exe = shutil.which("tailscale") or str(Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Tailscale" / "tailscale.exe")
    try:
        r = subprocess.run([exe, *args], capture_output=True, timeout=5, creationflags=NO_WINDOW)
        return json.loads(r.stdout or b"{}")
    except FileNotFoundError:
        return None
    except (OSError, subprocess.SubprocessError, ValueError):
        return {}


def tailscale(port: int) -> dict:
    """state: missing | off | ready (connected, address not turned on) | on"""
    st = _tailscale("status", "--json")
    if st is None:
        return {"state": "missing", "url": None}
    name = ((st.get("Self") or {}).get("DNSName") or "").rstrip(".")
    if st.get("BackendState") != "Running" or not name:
        return {"state": "off", "url": None}
    web = (_tailscale("serve", "status", "--json") or {}).get("Web") or {}
    for host, conf in web.items():
        for path, handler in (conf.get("Handlers") or {}).items():
            if path == "/" and str(handler.get("Proxy", "")).rstrip("/").endswith(f":{port}"):
                return {"state": "on", "url": f"https://{host.removesuffix(':443')}"}
    return {"state": "ready", "url": None}


def qr(url: str) -> str:
    out = io.BytesIO()
    segno.make(url, error="m").save(out, kind="svg", scale=5, border=3, dark="#101114", light="#ffffff", xmldecl=False)
    return out.getvalue().decode()


def status(port: int, code: str) -> dict:
    ip = wifi_address()
    ts = tailscale(port)
    wifi = f"http://{ip}:{port}" if ip else None
    best = ts["url"] or wifi
    # After #, the code never reaches a server log.
    return {"port": port, "tailscale": ts, "url": best, "qr": qr(f"{best}/#pair={code}") if best else None}
