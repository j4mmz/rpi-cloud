# ------ [CONFIGURATION] ------
# Every setting comes from an environment variable with a default. An empty variable counts as undefined.
import os
from contextlib import suppress
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _env(name: str, default: str) -> str:
    value = os.environ.get(name, "").strip()
    return value or default


def _num(name: str, default: float) -> float:
    try:
        return float(_env(name, str(default)))
    except ValueError:
        raise SystemExit(f"{name} must be a number") from None


# ------ [PATHS] ------
# Where the user's files, the application data and the compiled interface live.
GB = 1024**3

STORAGE_DIR = Path(_env("MYCLOUD_STORAGE", str(BASE_DIR / "storage"))).resolve()
DATA_DIR = Path(_env("MYCLOUD_DATA", str(BASE_DIR / "data"))).resolve()
FRONTEND_DIR = Path(_env("MYCLOUD_FRONTEND", str(BASE_DIR / "frontend" / "dist"))).resolve()

# ------ [SESSIONS AND LOGIN] ------
# First user, session length, cookie, CSRF header, trusted proxies and brute-force limits.
INITIAL_USER = _env("MYCLOUD_USER", "admin")

SESSION_HOURS = _num("MYCLOUD_SESSION_HOURS", 8)
COOKIE_NAME = "mycloud_session"
CSRF_HEADER = "x-requested-with"
CSRF_VALUE = "mycloud"

SECURE_COOKIE = _env("MYCLOUD_SECURE_COOKIE", "auto").lower()

TRUSTED_PROXIES = [p.strip() for p in _env("MYCLOUD_TRUSTED_PROXIES", "").split(",") if p.strip()]

MAX_LOGIN_FAILS = 5
LOGIN_LOCK_SECONDS = 300
MAX_USER_FAILS = 20
USER_LOCK_SECONDS = 900

PASSWORD_MIN = 8
PASSWORD_MAX = 256

RATE_LIMIT = int(_num("MYCLOUD_RATE_LIMIT", 1200))
MAX_BODY = 1024 * 1024

# ------ [RESERVED FOLDER] ------
# Internal folder inside the storage. Sharing its disk makes moving a file to the trash an instant rename.
RESERVED = ".mycloud"
RESERVED_DIR = STORAGE_DIR / RESERVED
TRASH_DIR = RESERVED_DIR / "trash"
TMP_DIR = RESERVED_DIR / "tmp"
UPLOADS_DIR = RESERVED_DIR / "uploads"
THUMBS_DIR = RESERVED_DIR / "thumbs"

# ------ [LIMITS] ------
# Disk safety margin, maximum file size, total quota, trash lifetime and resumable upload settings.
DISK_RESERVE = 200 * 1024 * 1024
MAX_UPLOAD = int(_num("MYCLOUD_MAX_UPLOAD_GB", 0) * GB)
QUOTA = int(_num("MYCLOUD_QUOTA_GB", 0) * GB)
TRASH_DAYS = _num("MYCLOUD_TRASH_DAYS", 30)
UPLOAD_CHUNK = 8 * 1024 * 1024
UPLOAD_EXPIRE_HOURS = 48
SIZE_RESCAN_MINUTES = _num("MYCLOUD_SIZE_RESCAN_MIN", 30)

# ------ [BACKUPS] ------
# Automatic copies of the data folder: destination, frequency and how many are kept.
BACKUP_DIR = Path(_env("MYCLOUD_BACKUP_DIR", str(DATA_DIR / "backups"))).resolve()
BACKUP_HOURS = _num("MYCLOUD_BACKUP_HOURS", 24)
BACKUP_KEEP = int(_num("MYCLOUD_BACKUP_KEEP", 7))

# ------ [FOLDER CREATION] ------
# Importing this module is enough to have every working folder ready. Only the owner can open the data folder.
STORAGE_DIR.mkdir(parents=True, exist_ok=True)
DATA_DIR.mkdir(parents=True, exist_ok=True)
with suppress(OSError):
    DATA_DIR.chmod(0o700)
for _d in (TRASH_DIR, TMP_DIR, UPLOADS_DIR, THUMBS_DIR):
    _d.mkdir(parents=True, exist_ok=True)
