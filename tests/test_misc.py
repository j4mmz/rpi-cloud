# ------ [OTHER TESTS] ------
# WebSocket, headers, rate limit, activity log, backups and command line.
import os
import subprocess
import sys
import zipfile

import pytest
from conftest import H, PASSWORD, ROOT, TMP, USER
from starlette.websockets import WebSocketDisconnect

import main
from backend import activity, auth, backup, db, routes
from backend.config import COOKIE_NAME, DATA_DIR


# ------ [WEBSOCKET] ------
# Live messages, foreign origins, heartbeat and closing after signing out.
def test_ws_hello_and_live_log(client):
    with client.websocket_connect("/api/ws", headers={"origin": "http://testserver"}) as ws:
        assert ws.receive_json() == {"type": "hello"}
        client.post("/api/folders", json={"name": "live"}, headers=H)
        for _ in range(50):
            msg = ws.receive_json()
            if msg["type"] == "log" and msg["entry"]["kind"] == "MKDIR":
                assert msg["entry"]["msg"] == "live"
                break
        else:
            pytest.fail("the MKDIR event never arrived")


def test_ws_rejects_foreign_origin_and_no_session(client, anon):
    with pytest.raises(WebSocketDisconnect) as e:
        with client.websocket_connect("/api/ws", headers={"origin": "http://evil.example"}) as ws:
            ws.receive_json()
    assert e.value.code == 4401
    client.cookies.clear()
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/api/ws") as ws:
            ws.receive_json()


def test_ws_ping_when_idle(client, monkeypatch):
    monkeypatch.setattr(routes, "WS_HEARTBEAT", 0.1)
    with client.websocket_connect("/api/ws") as ws:
        assert ws.receive_json()["type"] == "hello"
        assert any(ws.receive_json()["type"] == "ping" for _ in range(10))


def test_ws_closed_after_logout(client, monkeypatch):
    monkeypatch.setattr(routes, "WS_HEARTBEAT", 0.1)
    token = client.cookies.get(COOKIE_NAME)
    with client.websocket_connect("/api/ws") as ws:
        ws.receive_json()
        auth.revoke_session(auth.decode_session(token)["sid"])
        with pytest.raises(WebSocketDisconnect) as e:
            for _ in range(10):
                ws.receive_json()
        assert e.value.code == 4401


# ------ [HEADERS AND RATE LIMIT] ------
# Security headers, no public API docs and 429 answers.
def test_security_headers(client):
    r = client.get("/api/me")
    assert "default-src 'self'" in r.headers["content-security-policy"]
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["referrer-policy"] == "no-referrer"
    assert r.headers["cache-control"] == "no-store"
    assert client.get("/").headers["content-security-policy"]


def test_large_bodies_refused_before_reading_them(anon):
    big = b'{"username": "' + b"x" * 2_000_000 + b'", "password": "x"}'
    assert anon.post("/api/login", content=big, headers=H).status_code == 413
    assert anon.post("/api/login", content=iter([b"{}"]), headers=H).status_code == 411


def test_no_api_docs(client):
    for p in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(p).status_code == 404


def test_rate_limit_bucket(client, monkeypatch):
    monkeypatch.setattr(main, "RATE_LIMIT", 5)
    main._buckets.clear()
    codes = [client.get("/api/me").status_code for _ in range(7)]
    assert codes[:5] == [200] * 5 and codes[5:] == [429, 429]
    r = client.get("/api/me")
    assert r.headers["retry-after"] and r.headers["content-security-policy"]
    assert client.get("/").status_code == 200
    main._buckets.clear()


# ------ [ACTIVITY LOG] ------
# Exact pruning and maximum page size.
def test_log_pruning_is_exact(monkeypatch):
    monkeypatch.setattr(activity, "KEEP", 10)
    for i in range(25):
        activity.add("TEST", f"n{i}")
    with db.connect() as c:
        last = c.execute("SELECT MAX(id) FROM log").fetchone()[0]
        n = c.execute("SELECT COUNT(*) FROM log WHERE id > ?", (last - 10,)).fetchone()[0]
        older = c.execute("SELECT COUNT(*) FROM log WHERE id <= ?", (last - 10,)).fetchone()[0]
    assert n == 10 and older == 0


def test_log_endpoint_limits(client):
    assert len(client.get("/api/log?limit=99999").json()) <= 500


# ------ [BACKUPS AND COMMAND LINE] ------
# Contents of a backup and every command of manage.py.
def test_backup_create_and_prune(tmp_path):
    for _ in range(4):
        out = backup.create(tmp_path, keep=3)
    copies = backup.existing(tmp_path)
    assert len(copies) == 3 and out in copies
    z = zipfile.ZipFile(out)
    assert sorted(z.namelist()) == ["mycloud.db", "secret.key", "users.json"]
    assert z.read("secret.key") == (DATA_DIR / "secret.key").read_bytes()
    restored = tmp_path / "restored.db"
    restored.write_bytes(z.read("mycloud.db"))
    import sqlite3
    con = sqlite3.connect(restored)
    assert con.execute("SELECT COUNT(*) FROM sqlite_master WHERE name = 'sessions'").fetchone()[0] == 1
    assert con.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0
    con.close()


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions")
def test_private_files_are_only_for_the_owner(client, tmp_path):
    db.init()
    files = [DATA_DIR, db.DB_PATH, DATA_DIR / "users.json", DATA_DIR / "secret.key", backup.create(tmp_path)]
    assert [oct(f.stat().st_mode & 0o077) for f in files] == ["0o0"] * len(files)


def _manage(*args, stdin=""):
    env = {**os.environ, "MYCLOUD_STORAGE": str(TMP / "storage"), "MYCLOUD_DATA": str(TMP / "data")}
    return subprocess.run([sys.executable, str(ROOT / "manage.py"), *args], capture_output=True, text=True,
                          env=env, cwd=ROOT, timeout=60, input=stdin)


def test_manage_users_sessions_backup_unlock(client, tmp_path):
    assert USER in _manage("users").stdout
    assert "open session(s)" in _manage("sessions").stdout
    out = _manage("backup", str(tmp_path)).stdout
    assert "Backup created" in out and backup.existing(tmp_path)
    auth.register_fail("9.9.9.9")
    assert "deleted" in _manage("unlock").stdout and auth.locked("9.9.9.9") == 0
    assert _manage("nothing").returncode != 0


def test_manage_logout_all(client):
    assert client.get("/api/me").status_code == 200
    assert "closed" in _manage("logout-all").stdout
    assert client.get("/api/me").status_code == 401


# ------ [START-UP] ------
# Message without a compiled interface and creation of the first user.
def test_frontend_missing_message(anon):
    r = anon.get("/")
    assert r.status_code == 200 and "npm run build" in r.text


def test_initial_user_exists():
    assert auth.verify_password(auth.load_users()[USER]["hash"], PASSWORD)
