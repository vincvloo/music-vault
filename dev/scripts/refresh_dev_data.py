"""Replace dev/data/vault.db with a copy of the app's database, without keys, tokens and PIN.
The app may be running: this only reads its database."""

import sqlite3
import sys
from contextlib import closing
from pathlib import Path

from vault.backup import SECRETS

ROOT = Path(__file__).resolve().parents[2]
source, target = ROOT / "app" / "data" / "vault.db", ROOT / "dev" / "data" / "vault.db"

if not source.exists():
    sys.exit(f"No app database at {source}")
target.parent.mkdir(parents=True, exist_ok=True)
temp = target.with_name("refresh.tmp")
temp.unlink(missing_ok=True)
try:
    with closing(sqlite3.connect(f"{source.as_uri()}?mode=ro", uri=True)) as src, closing(sqlite3.connect(temp)) as dst:
        src.backup(dst)
        dst.execute("PRAGMA journal_mode=DELETE")
        dst.executemany("DELETE FROM settings WHERE key = ?", [(k,) for k in (*SECRETS, "backup_copy_folder")])
        dst.commit()
        dst.execute("VACUUM")
    for old in (target, target.with_name("vault.db-wal"), target.with_name("vault.db-shm")):
        old.unlink(missing_ok=True)
    temp.replace(target)
except PermissionError:
    sys.exit("The dev version is running. Close its window, then run this again.")
finally:
    temp.unlink(missing_ok=True)
print(f"Dev data refreshed: {target}")
