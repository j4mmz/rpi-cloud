# ------ [DATA BACKUPS] ------
# ZIP copies of users, signing key and database. The user's files are not included.
import os
import sqlite3
import time
import zipfile
from pathlib import Path

from .config import BACKUP_DIR, BACKUP_HOURS, BACKUP_KEEP, DATA_DIR
from .db import DB_PATH

PREFIX = "mycloud-data-"


# ------ [CREATE] ------
# Uses SQLite's own backup API, so the copy is consistent while the server is running. Only the owner can read it,
# and open sessions are left out so that a stolen copy cannot be used to enter.
def create(dest_dir: Path = BACKUP_DIR, keep: int = BACKUP_KEEP) -> Path:
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    out = dest_dir / f"{PREFIX}{stamp}.zip"
    k = 1
    while out.exists():
        out = dest_dir / f"{PREFIX}{stamp}-{k}.zip"
        k += 1
    tmp_db = dest_dir / f".{out.stem}.db"
    part = out.with_name(out.name + ".part")
    try:
        if DB_PATH.exists():
            os.close(os.open(tmp_db, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
            src = sqlite3.connect(DB_PATH)
            dst = sqlite3.connect(tmp_db)
            try:
                src.backup(dst)
                dst.execute("DELETE FROM sessions")
                dst.commit()
                dst.execute("PRAGMA journal_mode=DELETE")
                dst.execute("VACUUM")
            finally:
                dst.close()
                src.close()
        fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f, zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as z:
            for name in ("users.json", "secret.key"):
                if (DATA_DIR / name).exists():
                    z.write(DATA_DIR / name, name)
            if tmp_db.exists():
                z.write(tmp_db, "mycloud.db")
        os.replace(part, out)
    finally:
        tmp_db.unlink(missing_ok=True)
        part.unlink(missing_ok=True)
    prune(dest_dir, keep)
    return out


# ------ [ROTATION] ------
# Lists the existing copies, deletes the oldest ones and decides when the next one is due.
def existing(dest_dir: Path = BACKUP_DIR) -> list[Path]:
    if not dest_dir.is_dir():
        return []
    return sorted(dest_dir.glob(f"{PREFIX}*.zip"), key=lambda p: p.stat().st_mtime)


def prune(dest_dir: Path = BACKUP_DIR, keep: int = BACKUP_KEEP):
    copies = existing(dest_dir)
    for old in copies[: max(0, len(copies) - max(1, keep))]:
        old.unlink(missing_ok=True)


def due() -> bool:
    if not BACKUP_HOURS:
        return False
    copies = existing()
    return not copies or time.time() - copies[-1].stat().st_mtime > BACKUP_HOURS * 3600
