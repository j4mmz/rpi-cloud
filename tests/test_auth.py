# ------ [AUTHENTICATION TESTS] ------
# Login, cookies, sessions, passwords, brute force and proxies.
import os
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from starlette.datastructures import Headers
from conftest import H, PASSWORD, USER

from backend import auth, db
from backend.config import COOKIE_NAME


def login(c, user=USER, pw=PASSWORD, headers=H):
    return c.post("/api/login", json={"username": user, "password": pw}, headers=headers)


# ------ [LOGIN AND COOKIE] ------
# Attributes of the cookie, identical answers for any failure and nothing secret in the log.
def test_login_ok_sets_httponly_strict_cookie(anon):
    r = login(anon)
    assert r.status_code == 200 and r.json()["user"] == USER
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "path=/" in cookie
    assert "secure" not in cookie
    assert anon.get("/api/me").json()["user"] == USER


def test_login_wrong_password_and_unknown_user_same_answer(anon):
    a = login(anon, pw="wrong-pass-123")
    b = login(anon, user="nobody", pw="wrong-pass-123")
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json()


def test_login_needs_csrf_header(anon):
    assert login(anon, headers={}).status_code == 403


def test_login_failure_not_logging_password(client):
    login(client, pw="secret-that-must-not-leak")
    text = str(client.get("/api/log?limit=50").json())
    assert "secret-that-must-not-leak" not in text and "scrypt$" not in text


# ------ [SESSIONS] ------
# Tampered tokens, sign out, remote sign out and expiry.
def test_api_requires_session(anon):
    for path in ("/api/me", "/api/files", "/api/log", "/api/trash", "/api/usage", "/api/sessions"):
        assert anon.get(path).status_code == 401, path


def test_tampered_or_garbage_token_rejected(client):
    token = client.cookies.get(COOKIE_NAME)
    head, payload, sig = token.split(".")
    for bad in (f"{head}.{payload}.{sig[:-2]}AA", "a.b.c", "", "garbage"):
        client.cookies.set(COOKIE_NAME, bad)
        assert client.get("/api/me").status_code == 401


def test_mutations_need_csrf_header(client):
    assert client.post("/api/folders", json={"name": "x"}).status_code == 403
    assert client.post("/api/folders", json={"name": "x"}, headers=H).status_code == 200


def test_logout_revokes_token_server_side(client):
    stolen = client.cookies.get(COOKIE_NAME)
    assert client.post("/api/logout", headers=H).status_code == 200
    client.cookies.set(COOKIE_NAME, stolen)
    assert client.get("/api/me").status_code == 401


def test_sessions_list_and_remote_revoke(client, app_client):
    mine = client.cookies.get(COOKIE_NAME)
    other = auth.create_token(USER, "10.0.0.9", "other-browser")
    rows = client.get("/api/sessions").json()
    assert len(rows) >= 2 and sum(r["current"] for r in rows) == 1
    other_sid = [r["id"] for r in rows if r["ip"] == "10.0.0.9"][0]
    assert client.delete(f"/api/sessions/{other_sid}", headers=H).status_code == 200
    assert auth.decode_token(other) is None and auth.decode_token(mine) == USER
    assert client.delete("/api/sessions/missing", headers=H).status_code == 404


def test_revoke_all_other_sessions(client):
    others = [auth.create_token(USER) for _ in range(3)]
    assert client.delete("/api/sessions", headers=H).json()["closed"] >= 3
    assert all(auth.decode_token(t) is None for t in others)
    assert client.get("/api/me").status_code == 200


def test_expired_session_rejected(client):
    with db.connect() as c:
        c.execute("UPDATE sessions SET expires = ?", (int(time.time()) - 1,))
    assert client.get("/api/me").status_code == 401


# ------ [PASSWORDS] ------
# Changing the password and the policy it has to meet.
def test_change_password_flow(client):
    old_other = auth.create_token(USER)
    r = client.post("/api/password", json={"current": "wrong", "new": "Another-key-99"}, headers=H)
    assert r.status_code == 403
    r = client.post("/api/password", json={"current": PASSWORD, "new": "short"}, headers=H)
    assert r.status_code == 400 and "8" in r.json()["detail"]
    r = client.post("/api/password", json={"current": PASSWORD, "new": "Another-key-99"}, headers=H)
    assert r.status_code == 200
    assert client.get("/api/me").status_code == 200
    assert auth.decode_token(old_other) is None
    assert login(client, pw=PASSWORD).status_code == 401
    assert login(client, pw="Another-key-99").status_code == 200
    auth.set_password(USER, PASSWORD)


def test_password_change_needs_csrf(client):
    r = client.post("/api/password", json={"current": PASSWORD, "new": "Another-key-99"})
    assert r.status_code == 403


@pytest.mark.parametrize("pw,ok", [
    ("short", False), ("12345678", False), ("password", False), ("aaaaaaaaaa", False), ("alice-key-1", False),
    ("mycloud2026", False), ("Horse-Staple-7", True), ("x" * 257, False), ("abcdEFG1", True),
])
def test_password_policy(pw, ok):
    assert (auth.password_problem(pw, USER) is None) == ok


# ------ [BRUTE FORCE] ------
# Locks per address and per user, and how long they last.
def test_bruteforce_ip_lock_persists_in_db(anon):
    for _ in range(5):
        assert login(anon, pw="wrong-pass-123").status_code == 401
    r = login(anon)
    assert r.status_code == 429 and "Wait" in r.json()["detail"]
    with db.connect() as c:
        assert c.execute("SELECT COUNT(*) FROM login_fail WHERE ip = 'testclient'").fetchone()[0] == 5


def test_bruteforce_user_lock_from_many_ips(anon):
    for i in range(20):
        auth.register_fail(f"10.1.0.{i}", USER)
    assert login(anon).status_code == 429
    assert login(anon, user="other", pw="wrong-pass-123").status_code == 401


def test_parallel_attempts_do_not_slip_through(anon):
    def attempt(n):
        return login(anon, pw=f"wrong-pass-{n}").status_code

    with ThreadPoolExecutor(30) as pool:
        codes = list(pool.map(attempt, range(60)))
    assert codes.count(401) == 5 and codes.count(429) == 55


def test_lock_wait_seconds():
    with db.connect() as c:
        c.execute("DELETE FROM login_fail")
    assert auth.locked("1.2.3.4") == 0
    for _ in range(5):
        auth.register_fail("1.2.3.4")
    assert 290 <= auth.locked("1.2.3.4") <= 301
    auth.clear_fails("1.2.3.4")
    assert auth.locked("1.2.3.4") == 0


# ------ [PROXIES] ------
# Client address, scheme and host, with and without a trusted proxy.
def _conn(peer, headers=None, scheme="http"):
    pairs = headers.items() if isinstance(headers, dict) else headers or []
    return SimpleNamespace(client=SimpleNamespace(host=peer), headers=Headers(raw=[(k.encode(), v.encode()) for k, v in pairs]), url=SimpleNamespace(scheme=scheme))


@pytest.fixture
def proxies(monkeypatch):
    def set_(*nets):
        monkeypatch.setattr(auth, "TRUSTED_PROXIES", list(nets))
        auth._trusted_nets.cache_clear()
    yield set_
    auth._trusted_nets.cache_clear()


def test_client_ip_without_proxy_ignores_forwarded(proxies):
    proxies()
    assert auth.client_ip(_conn("203.0.113.5", {"x-forwarded-for": "1.1.1.1"})) == "203.0.113.5"


def test_client_ip_behind_trusted_proxy(proxies):
    proxies("172.16.0.0/12", "127.0.0.1")
    c = _conn("172.20.0.3", {"x-forwarded-for": "6.6.6.6, 198.51.100.7"})
    assert auth.client_ip(c) == "198.51.100.7"
    assert auth.client_ip(_conn("127.0.0.1", {"x-forwarded-for": "198.51.100.7, 172.20.0.3"})) == "198.51.100.7"
    assert auth.client_ip(_conn("198.51.100.99", {"x-forwarded-for": "1.1.1.1"})) == "198.51.100.99"


def test_client_ip_with_a_repeated_or_broken_header(proxies):
    proxies("127.0.0.1")
    assert auth.client_ip(_conn("127.0.0.1", [("x-forwarded-for", "6.6.6.6"), ("x-forwarded-for", "198.51.100.7")])) == "198.51.100.7"
    assert auth.client_ip(_conn("127.0.0.1", {"x-forwarded-for": "6.6.6.6, not-an-address"})) == "127.0.0.1"
    assert auth.client_ip(_conn("127.0.0.1")) == "127.0.0.1"


def test_https_and_host_detection_behind_proxy(proxies):
    proxies("172.16.0.0/12")
    trusted = _conn("172.20.0.3", {"x-forwarded-proto": "https", "x-forwarded-host": "cloud.home", "host": "mycloud:8000"})
    untrusted = _conn("8.8.8.8", {"x-forwarded-proto": "https", "x-forwarded-host": "evil", "host": "mycloud:8000"})
    assert auth.is_https(trusted) and auth.public_host(trusted) == "cloud.home"
    assert not auth.is_https(untrusted) and auth.public_host(untrusted) == "mycloud:8000"
    assert auth.is_https(_conn("8.8.8.8", scheme="https"))


def test_cookie_secure_modes(monkeypatch):
    c = _conn("8.8.8.8")
    monkeypatch.setattr(auth, "SECURE_COOKIE", "1")
    assert auth.cookie_secure(c)
    monkeypatch.setattr(auth, "SECURE_COOKIE", "auto")
    assert not auth.cookie_secure(c) and auth.cookie_secure(_conn("8.8.8.8", scheme="https"))


def test_bad_trusted_proxy_config(proxies):
    proxies("not-an-ip")
    with pytest.raises(SystemExit):
        auth.client_ip(_conn("1.2.3.4"))


# ------ [FIRST START] ------
# The initial password must meet the policy, or be generated.
def test_initial_password_policy_enforced(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(auth, "USERS_FILE", tmp_path / "users.json")
    monkeypatch.setenv("MYCLOUD_INITIAL_PASSWORD", "1234")
    with pytest.raises(SystemExit):
        auth.ensure_initial_user()
    monkeypatch.setattr(auth, "FIRST_PASSWORD_FILE", tmp_path / "initial-password.txt")
    monkeypatch.setenv("MYCLOUD_INITIAL_PASSWORD", "")
    auth.ensure_initial_user()
    password = auth.FIRST_PASSWORD_FILE.read_text().strip()
    assert auth.verify_password(auth.load_users()[USER]["hash"], password)
    assert password not in capsys.readouterr().out
    assert os.name == "nt" or auth.FIRST_PASSWORD_FILE.stat().st_mode & 0o777 == 0o600
    auth.set_password(USER, "Another-safe-pass-2")
    assert not auth.FIRST_PASSWORD_FILE.exists()
