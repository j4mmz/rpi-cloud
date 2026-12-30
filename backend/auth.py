# ------ [AUTHENTICATION] ------
# Passwords, signed tokens, server-side sessions, cookies, client address and brute-force protection.
import base64
import hashlib
import hmac
import ipaddress
import json
import os
import secrets
import threading
import time
from functools import lru_cache

from fastapi import HTTPException, Request

from . import db
from .config import (
    COOKIE_NAME, CSRF_HEADER, CSRF_VALUE, DATA_DIR, INITIAL_USER, LOGIN_LOCK_SECONDS, MAX_LOGIN_FAILS, MAX_USER_FAILS,
    PASSWORD_MAX, PASSWORD_MIN, SECURE_COOKIE, SESSION_HOURS, TRUSTED_PROXIES, USER_LOCK_SECONDS,
)

# ------ [SECRET FILES] ------
# Users and signing key are written atomically and only their owner can read them.
USERS_FILE = DATA_DIR / "users.json"
FIRST_PASSWORD_FILE = DATA_DIR / "initial-password.txt"
KEY_FILE = DATA_DIR / "secret.key"


def _private_write(path, data: bytes):
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def _secret() -> bytes:
    if not KEY_FILE.exists():
        _private_write(KEY_FILE, os.urandom(32))
    return KEY_FILE.read_bytes()


# ------ [PASSWORD HASHING] ------
# Salted scrypt with constant-time comparison.
_SCRYPT = dict(n=2**14, r=8, p=1, dklen=32)


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
    return f"scrypt${salt.hex()}${dk.hex()}"


def verify_password(stored: str, password: str) -> bool:
    try:
        _, salt, digest = stored.split("$")
        dk = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), **_SCRYPT)
        return hmac.compare_digest(dk.hex(), digest)
    except Exception:
        return False


# ------ [USERS] ------
# A small JSON file with one hash per user.
def load_users() -> dict:
    if not USERS_FILE.exists():
        return {}
    return json.loads(USERS_FILE.read_text(encoding="utf-8"))


def save_users(users: dict):
    _private_write(USERS_FILE, json.dumps(users, indent=2).encode())


# ------ [PASSWORD POLICY] ------
# Returns the reason a password is not acceptable, or None.
_COMMON = {
    "password", "password1", "12345678", "123456789", "1234567890", "qwertyui", "qwerty123", "11111111",
    "00000000", "iloveyou", "contraseña", "contrasena", "abcd1234", "abc12345", "mycloud1", "raspberry",
}


def password_problem(password: str, username: str = "") -> str | None:
    if len(password) < PASSWORD_MIN:
        return f"The password must have at least {PASSWORD_MIN} characters"
    if len(password) > PASSWORD_MAX:
        return f"The password is too long (max. {PASSWORD_MAX})"
    low = password.lower()
    if username and username.lower() in low:
        return "The password cannot contain the username"
    if low in _COMMON or low.startswith("mycloud"):
        return "That password is too common"
    if len(set(password)) < 4:
        return "The password needs at least 4 different characters"
    return None


# ------ [ACCOUNT CREATION] ------
# Changing a password closes that user's sessions. The first start creates the initial user; a generated password
# goes to a private file, never to the logs, and the file disappears when the password is changed.
def set_password(username: str, password: str):
    users = load_users()
    users[username] = {"hash": hash_password(password)}
    save_users(users)
    revoke_user_sessions(username)
    if username == INITIAL_USER:
        FIRST_PASSWORD_FILE.unlink(missing_ok=True)


def ensure_initial_user():
    if load_users():
        return
    password = os.environ.get("MYCLOUD_INITIAL_PASSWORD") or None
    generated = password is None
    if generated:
        password = secrets.token_urlsafe(12)
    else:
        problem = password_problem(password, INITIAL_USER)
        if problem:
            raise SystemExit(f"MYCLOUD_INITIAL_PASSWORD is not valid: {problem}. Fix it or leave it empty to generate one.")
    set_password(INITIAL_USER, password)
    if generated:
        line = "=" * 58
        _private_write(FIRST_PASSWORD_FILE, f"{password}\n".encode())
        print(f"\n{line}\n  FIRST START · user: {INITIAL_USER}\n  Its password is in {FIRST_PASSWORD_FILE}\n"
              f"  Change it with:  python manage.py passwd {INITIAL_USER}\n{line}\n", flush=True)


# ------ [TOKENS] ------
# HS256 tokens tied to a row of the sessions table and to the current password, so both can revoke them.
def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sign(body: str) -> str:
    return _b64(hmac.new(_secret(), body.encode(), hashlib.sha256).digest())


def _pw_stamp(username: str) -> str:
    user = load_users().get(username)
    return user["hash"][-8:] if user else ""


def create_token(username: str, ip: str = "-", agent: str = "") -> str:
    sid = secrets.token_hex(16)
    now = int(time.time())
    exp = int(now + SESSION_HOURS * 3600)
    with db.connect() as c:
        c.execute("INSERT INTO sessions VALUES (?, ?, ?, ?, ?, ?)", (sid, username, now, exp, ip, agent[:200]))
    header = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    payload = _b64(json.dumps({"sub": username, "exp": exp, "v": _pw_stamp(username), "sid": sid}).encode())
    return f"{header}.{payload}.{_sign(f'{header}.{payload}')}"


def decode_session(token: str | None) -> dict | None:
    try:
        header, payload, sig = (token or "").split(".")
        if not hmac.compare_digest(sig, _sign(f"{header}.{payload}")):
            return None
        data = json.loads(_unb64(payload))
        user, sid = data["sub"], data["sid"]
        if time.time() > data["exp"] or data.get("v") != _pw_stamp(user):
            return None
        with db.connect() as c:
            row = c.execute("SELECT user, expires FROM sessions WHERE id = ?", (sid,)).fetchone()
        if row is None or row["user"] != user or time.time() > row["expires"]:
            return None
        return {"user": user, "sid": sid}
    except Exception:
        return None


def decode_token(token: str | None) -> str | None:
    s = decode_session(token)
    return s["user"] if s else None


# ------ [SESSION MANAGEMENT] ------
# Closes one or all of the sessions of a user, lists them and removes the expired ones.
def revoke_session(sid: str, user: str | None = None) -> bool:
    with db.connect() as c:
        if user is None:
            cur = c.execute("DELETE FROM sessions WHERE id = ?", (sid,))
        else:
            cur = c.execute("DELETE FROM sessions WHERE id = ? AND user = ?", (sid, user))
    return cur.rowcount > 0


def revoke_user_sessions(user: str, keep: str | None = None) -> int:
    with db.connect() as c:
        cur = c.execute("DELETE FROM sessions WHERE user = ? AND id != ?", (user, keep or ""))
    return cur.rowcount


def list_sessions(user: str) -> list[dict]:
    with db.connect() as c:
        rows = c.execute(
            "SELECT id, created, expires, ip, agent FROM sessions WHERE user = ? AND expires > ? ORDER BY created DESC",
            (user, int(time.time())),
        ).fetchall()
    return [dict(r) for r in rows]


def purge_expired():
    now = time.time()
    with db.connect() as c:
        c.execute("DELETE FROM sessions WHERE expires < ?", (int(now),))
        c.execute("DELETE FROM login_fail WHERE ts < ?", (now - max(LOGIN_LOCK_SECONDS, USER_LOCK_SECONDS),))


# ------ [SESSION COOKIE] ------
# HttpOnly and SameSite=Strict; Secure whenever the visit arrives over HTTPS.
def set_session_cookie(response, request: Request, token: str):
    response.set_cookie(
        COOKIE_NAME, token, max_age=int(SESSION_HOURS * 3600),
        httponly=True, samesite="strict", secure=cookie_secure(request), path="/",
    )


# ------ [TRUSTED PROXIES] ------
# X-Forwarded-* headers are only believed when they come from a proxy listed in the configuration.
@lru_cache(maxsize=1)
def _trusted_nets():
    nets = []
    for p in TRUSTED_PROXIES:
        try:
            nets.append(ipaddress.ip_network(p, strict=False))
        except ValueError:
            raise SystemExit(f"MYCLOUD_TRUSTED_PROXIES: '{p}' is not a valid IP address or network") from None
    return nets


def _ip(text: str | None):
    try:
        return ipaddress.ip_address(text or "")
    except ValueError:
        return None


def _is_trusted(host: str | None) -> bool:
    ip = _ip(host)
    return ip is not None and any(ip in n for n in _trusted_nets())


def _peer(conn) -> str | None:
    return conn.client.host if conn.client else None


def client_ip(conn) -> str:
    peer = _peer(conn) or "-"
    if not _is_trusted(peer):
        return peer
    for hop in reversed(",".join(conn.headers.getlist("x-forwarded-for")).split(",")):
        ip = _ip(hop.strip())
        if ip is None:
            return peer
        if not _is_trusted(str(ip)):
            return str(ip)
    return peer


def is_https(conn) -> bool:
    if conn.url.scheme in ("https", "wss"):
        return True
    if _is_trusted(_peer(conn)):
        return conn.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower() in ("https", "wss")
    return False


def public_host(conn) -> str:
    if _is_trusted(_peer(conn)) and conn.headers.get("x-forwarded-host"):
        return conn.headers["x-forwarded-host"].split(",")[0].strip()
    return conn.headers.get("host", "")


def cookie_secure(conn) -> bool:
    if SECURE_COOKIE in ("1", "true", "yes", "on"):
        return True
    if SECURE_COOKIE in ("0", "false", "no", "off"):
        return False
    return is_https(conn)


# ------ [REQUEST GUARDS] ------
# Dependencies used by the routes: valid session, plus a custom header on every request that changes
# something.
def check_csrf(request: Request):
    if request.headers.get(CSRF_HEADER) != CSRF_VALUE:
        raise HTTPException(403, "Request not allowed")


def current_session(request: Request) -> dict:
    session = decode_session(request.cookies.get(COOKIE_NAME))
    if not session:
        raise HTTPException(401, "Invalid or expired session")
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        check_csrf(request)
    return session


def current_user(request: Request) -> str:
    return current_session(request)["user"]


# ------ [BRUTE-FORCE LOCK] ------
# Failed logins are stored in SQLite, so a restart does not clear them. They are limited per address and per
# user. Checks go one at a time, so parallel attempts cannot slip through or fill the memory.
class Locked(Exception):
    def __init__(self, seconds: int):
        self.seconds = seconds


_check_lock = threading.Lock()
_DUMMY_HASH = hash_password("no-such-user")


def check_password(username: str, password: str, ip: str) -> bool:
    who = username[:64]
    with _check_lock:
        wait = locked(ip, who)
        if wait:
            raise Locked(wait)
        record = load_users().get(username)
        ok = verify_password(record["hash"] if record else _DUMMY_HASH, password[:PASSWORD_MAX + 1]) and record is not None
        if ok:
            clear_fails(ip)
        else:
            register_fail(ip, who)
    return ok


def locked(ip: str, user: str = "") -> int:
    now = time.time()
    wait = 0
    with db.connect() as c:
        rows = c.execute(
            "SELECT ts FROM login_fail WHERE ip = ? AND ts > ? ORDER BY ts", (ip, now - LOGIN_LOCK_SECONDS)
        ).fetchall()
        if len(rows) >= MAX_LOGIN_FAILS:
            wait = int(LOGIN_LOCK_SECONDS - (now - rows[-MAX_LOGIN_FAILS]["ts"])) + 1
        if user:
            rows = c.execute(
                "SELECT ts FROM login_fail WHERE user = ? AND ts > ? ORDER BY ts", (user, now - USER_LOCK_SECONDS)
            ).fetchall()
            if len(rows) >= MAX_USER_FAILS:
                wait = max(wait, int(USER_LOCK_SECONDS - (now - rows[-MAX_USER_FAILS]["ts"])) + 1)
    return wait


def register_fail(ip: str, user: str = ""):
    with db.connect() as c:
        c.execute("INSERT INTO login_fail (ts, ip, user) VALUES (?, ?, ?)", (time.time(), ip, user))


def clear_fails(ip: str):
    with db.connect() as c:
        c.execute("DELETE FROM login_fail WHERE ip = ?", (ip,))
