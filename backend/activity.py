# ------ [ACTIVITY LOG] ------
# Stores each action in SQLite, keeps only the last entries and announces it to every open tab.
import time

from . import db
from .hub import hub

KEEP = 5000


def add(kind: str, msg: str, user: str = "-", ip: str = "-") -> dict:
    ts = int(time.time() * 1000)
    with db.connect() as c:
        cur = c.execute("INSERT INTO log (ts, kind, msg, user, ip) VALUES (?, ?, ?, ?, ?)", (ts, kind, msg, user, ip))
        entry = {"id": cur.lastrowid, "ts": ts, "kind": kind, "msg": msg, "user": user, "ip": ip}
        c.execute("DELETE FROM log WHERE id <= ?", (entry["id"] - KEEP,))
    hub.publish({"type": "log", "entry": entry})
    return entry


def recent(limit: int = 100) -> list[dict]:
    with db.connect() as c:
        rows = c.execute("SELECT * FROM log ORDER BY id DESC LIMIT ?", (max(1, min(limit, 500)),)).fetchall()
    return [dict(r) for r in rows]
