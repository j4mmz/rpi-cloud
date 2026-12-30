# ------ [TEST ENVIRONMENT] ------
# Points every path to a temporary folder before importing the application: the real storage and data are
# never touched.
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="mycloud-tests-"))
USER = "alice"
PASSWORD = "Safe-test-pass-1"

os.environ.update({
    "MYCLOUD_STORAGE": str(TMP / "storage"),
    "MYCLOUD_DATA": str(TMP / "data"),
    "MYCLOUD_FRONTEND": str(TMP / "no-frontend"),
    "MYCLOUD_USER": USER,
    "MYCLOUD_INITIAL_PASSWORD": PASSWORD,
    "MYCLOUD_RATE_LIMIT": "0",
    "MYCLOUD_BACKUP_HOURS": "0",
    "MYCLOUD_SIZE_RESCAN_MIN": "0",
})
for var in ("MYCLOUD_TRUSTED_PROXIES", "MYCLOUD_QUOTA_GB", "MYCLOUD_MAX_UPLOAD_GB", "MYCLOUD_SECURE_COOKIE",
            "MYCLOUD_BACKUP_DIR"):
    os.environ.pop(var, None)
sys.path.insert(0, str(ROOT))

import pytest
from fastapi.testclient import TestClient

import main
from backend import db, sizes
from backend.config import RESERVED, STORAGE_DIR, TRASH_DIR, UPLOADS_DIR

# ------ [CLIENTS] ------
# "anon" has no session and "client" is signed in. Both start with an empty storage.
H = {"X-Requested-With": "mycloud"}


@pytest.fixture(scope="session")
def app_client():
    with TestClient(main.app) as c:
        yield c
    shutil.rmtree(TMP, ignore_errors=True)


def _wipe():
    sizes.wait_idle()
    for p in STORAGE_DIR.iterdir():
        if p.name == RESERVED:
            continue
        if p.is_dir() and not p.is_symlink():
            shutil.rmtree(p)
        else:
            p.unlink()
    for d in (TRASH_DIR, UPLOADS_DIR):
        for p in d.iterdir():
            shutil.rmtree(p) if p.is_dir() else p.unlink()
    with db.connect() as c:
        c.execute("DELETE FROM trash")
        c.execute("DELETE FROM login_fail")
    sizes.clear()


@pytest.fixture
def anon(app_client):
    _wipe()
    app_client.cookies.clear()
    return app_client


@pytest.fixture
def client(anon):
    r = anon.post("/api/login", json={"username": USER, "password": PASSWORD}, headers=H)
    assert r.status_code == 200, r.text
    return anon


# ------ [HELPERS] ------
# Create files directly on disk and detect whether symbolic links are allowed.
def put_file(rel: str, data: bytes = b"x") -> Path:
    p = STORAGE_DIR.joinpath(*rel.split("/"))
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return p


def can_symlink() -> bool:
    probe = TMP / "probe-link"
    try:
        os.symlink(TMP, probe, target_is_directory=True)
    except (OSError, NotImplementedError):
        return False
    probe.unlink()
    return True
