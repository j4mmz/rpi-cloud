# ------ [DATABASE] ------
# SQLite from the standard library. Each operation opens a short connection that commits only if nothing
# fails.
import os
import sqlite3
from contextlib import contextmanager, suppress

from .config import DATA_DIR

DB_PATH = DATA_DIR / "mycloud.db"


@contextmanager
def connect():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


# ------ [SCHEMA] ------
# Activity log, trash index, open sessions and failed logins. WAL mode lets readers work while something is
# written. Only the owner can read the files.
def init():
    os.close(os.open(DB_PATH, os.O_RDWR | os.O_CREAT, 0o600))
    for suffix in ("", "-wal", "-shm"):
        with suppress(OSError):
            os.chmod(f"{DB_PATH}{suffix}", 0o600)
    with connect() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.execute(
            """CREATE TABLE IF NOT EXISTS log (
                 id   INTEGER PRIMARY KEY AUTOINCREMENT,
                 ts   INTEGER NOT NULL,
                 kind TEXT NOT NULL,
                 msg  TEXT NOT NULL,
                 user TEXT NOT NULL,
                 ip   TEXT NOT NULL)"""
        )
        c.execute(
            """CREATE TABLE IF NOT EXISTS trash (
                 id         TEXT PRIMARY KEY,
                 name       TEXT NOT NULL,
                 from_dir   TEXT NOT NULL,
                 is_dir     INTEGER NOT NULL,
                 size       INTEGER NOT NULL,
                 deleted_at INTEGER NOT NULL)"""
        )
        c.execute(
            """CREATE TABLE IF NOT EXISTS sessions (
                 id      TEXT PRIMARY KEY,
                 user    TEXT NOT NULL,
                 created INTEGER NOT NULL,
                 expires INTEGER NOT NULL,
                 ip      TEXT NOT NULL,
                 agent   TEXT NOT NULL)"""
        )
        c.execute("CREATE INDEX IF NOT EXISTS sessions_user ON sessions(user)")
        c.execute(
            """CREATE TABLE IF NOT EXISTS login_fail (
                 ts   REAL NOT NULL,
                 ip   TEXT NOT NULL,
                 user TEXT NOT NULL)"""
        )
        c.execute("CREATE INDEX IF NOT EXISTS login_fail_ip ON login_fail(ip, ts)")
        c.execute("CREATE INDEX IF NOT EXISTS login_fail_user ON login_fail(user, ts)")
