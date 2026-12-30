# ------ [FILE TESTS] ------
# Paths, uploads, folders, trash, downloads and previews.
import io
import os
import threading
import time
import zipfile

import pytest
from conftest import TMP, H, can_symlink, put_file

from backend import sizes, storage
from backend.config import STORAGE_DIR, TMP_DIR, TRASH_DIR, UPLOADS_DIR


def names(client, path=""):
    return sorted(e["name"] for e in client.get("/api/files", params={"path": path}).json())


# ------ [SAFE PATHS AND NAMES] ------
# Attempts to leave the storage or to use reserved and invalid names.
@pytest.mark.parametrize("path", ["..", "../", "a/../../x", "../data", "a/..", "x\x00y"])
def test_path_traversal_rejected(client, path):
    assert client.get("/api/files", params={"path": path}).status_code == 400


@pytest.mark.parametrize("path", [".mycloud", ".mycloud/trash", "/.mycloud/tmp", "./.mycloud"])
def test_reserved_folder_hidden_and_forbidden(client, path):
    assert client.get("/api/files", params={"path": path}).status_code == 403
    assert ".mycloud" not in names(client)


def test_absolute_paths_stay_inside(client):
    put_file("a.txt", b"hello")
    assert client.get("/api/download", params={"path": "/a.txt"}).content == b"hello"
    assert client.get("/api/download", params={"path": "/etc/passwd"}).status_code == 404


@pytest.mark.skipif(not can_symlink(), reason="this system does not allow symbolic links")
def test_symlink_outside_is_hidden_and_forbidden(client):
    outside = TMP / "secret"
    outside.mkdir(exist_ok=True)
    (outside / "key.txt").write_text("no")
    os.symlink(outside, STORAGE_DIR / "leak", target_is_directory=True)
    os.symlink(storage.TRASH_DIR, STORAGE_DIR / "trashlink", target_is_directory=True)
    try:
        assert "leak" not in names(client)
        assert client.get("/api/files", params={"path": "leak"}).status_code == 403
        assert client.get("/api/download", params={"path": "leak/key.txt"}).status_code == 403
        assert client.get("/api/files", params={"path": "trashlink"}).status_code == 403
        assert "trashlink" not in names(client)
    finally:
        os.unlink(STORAGE_DIR / "leak")
        os.unlink(STORAGE_DIR / "trashlink")


@pytest.mark.parametrize("name", ["", ".", "..", "a/b", "a\\b", "x\x00", "é" * 200])
def test_bad_names_rejected(client, name):
    assert client.post("/api/folders", json={"name": name}, headers=H).status_code == 400


def test_reserved_name_at_root_rejected(client):
    assert client.post("/api/folders", json={"name": ".mycloud"}, headers=H).status_code == 400
    assert client.post("/api/upload", params={"name": ".mycloud"}, content=b"x", headers=H).status_code == 400


# ------ [LISTING AND SIZES] ------
# Fields of a listing and background folder sizes.
def test_list_dir_fields_and_dir_sizes(client):
    put_file("docs/a.txt", b"12345")
    put_file("docs/sub/b.txt", b"1234567890")
    put_file("root.txt", b"abc")
    rows = {e["name"]: e for e in client.get("/api/files").json()}
    assert rows["root.txt"] == {**rows["root.txt"], "is_dir": False, "size": 3, "count": 0, "tree_size": None}
    assert rows["docs"]["is_dir"] and rows["docs"]["size"] == 0 and rows["docs"]["count"] == 2
    sizes.wait_idle()
    rows = {e["name"]: e for e in client.get("/api/files").json()}
    assert rows["docs"]["tree_size"] == 15
    sub = client.get("/api/files", params={"path": "docs"}).json()
    assert [e["tree_size"] for e in sub if e["name"] == "sub"] == [10]


def test_dir_size_invalidated_on_upload(client):
    put_file("d/a.bin", b"x" * 100)
    sizes.compute("")
    assert sizes.get("d") == 100
    client.post("/api/upload", params={"path": "d", "name": "b.bin"}, content=b"y" * 50, headers=H)
    assert sizes.get("d", compute=False) is None and sizes.get("", compute=False) is None
    sizes.wait_idle()
    assert sizes.compute("d") == 150


def test_root_size_excludes_reserved_and_trash_counted_apart(client):
    put_file("a.bin", b"x" * 10)
    put_file("b.bin", b"x" * 20)
    client.post("/api/trash", json={"paths": ["b.bin"]}, headers=H)
    assert sizes.compute("") == 10
    assert sizes.compute(sizes.TRASH_KEY) == 20


# ------ [DIRECT UPLOAD] ------
# Repeated names, limits and simultaneous uploads.
def test_upload_raw_and_unique_names(client):
    for _ in range(3):
        r = client.post("/api/upload", params={"name": "photo.jpg"}, content=b"img", headers=H)
        assert r.status_code == 200
    assert names(client) == ["photo (1).jpg", "photo (2).jpg", "photo.jpg"]
    assert not list(TMP_DIR.glob("*.part"))


def test_upload_name_is_basename_only(client):
    r = client.post("/api/upload", params={"name": "../../evil.txt"}, content=b"x", headers=H)
    assert r.status_code == 200 and r.json()["path"] == "evil.txt"
    r = client.post("/api/upload", params={"name": "C:\\temp\\win.txt"}, content=b"x", headers=H)
    assert r.json()["path"] == "win.txt"


def test_upload_into_missing_folder(client):
    assert client.post("/api/upload", params={"path": "missing", "name": "a"}, content=b"x", headers=H).status_code == 404


def test_upload_rejected_when_disk_reserve_would_break(client, monkeypatch):
    monkeypatch.setattr(storage, "DISK_RESERVE", 10**18)
    r = client.post("/api/upload", params={"name": "a.bin"}, content=b"x" * 10, headers=H)
    assert r.status_code == 507 and "Disk full" in r.json()["detail"]


def test_max_upload_and_quota(client, monkeypatch):
    monkeypatch.setattr(storage, "MAX_UPLOAD", 100)
    r = client.post("/api/upload", params={"name": "big"}, content=b"x" * 101, headers=H)
    assert r.status_code == 413
    monkeypatch.setattr(storage, "MAX_UPLOAD", 0)
    monkeypatch.setattr(storage, "QUOTA", 150)
    put_file("existing.bin", b"x" * 100)
    sizes.clear()
    assert client.post("/api/upload", params={"name": "ok"}, content=b"x" * 40, headers=H).status_code == 200
    r = client.post("/api/upload", params={"name": "no"}, content=b"x" * 40, headers=H)
    assert r.status_code == 507 and "Quota" in r.json()["detail"]
    u = client.get("/api/usage").json()
    assert u["quota"] == 150 and u["disk_free"] > 0


def test_upload_must_declare_its_length(client):
    def body():
        yield b"x" * 100

    assert client.post("/api/upload", params={"name": "a"}, content=body(), headers=H).status_code == 411
    uid = client.post("/api/uploads", json={"name": "a.bin", "size": 100}, headers=H).json()["id"]
    assert client.put(f"/api/uploads/{uid}", params={"offset": 0}, content=body(), headers=H).status_code == 411


def test_unfinished_uploads_count_towards_the_quota(client, monkeypatch):
    monkeypatch.setattr(storage, "QUOTA", 150)
    first = client.post("/api/uploads", json={"name": "a", "size": 100}, headers=H)
    assert first.status_code == 200
    assert client.post("/api/uploads", json={"name": "b", "size": 100}, headers=H).status_code == 507
    assert client.post("/api/upload", params={"name": "c"}, content=b"x" * 100, headers=H).status_code == 507
    client.delete(f"/api/uploads/{first.json()['id']}", headers=H)
    direct = storage.begin_upload("", "d", 100)
    assert client.post("/api/upload", params={"name": "c"}, content=b"x" * 100, headers=H).status_code == 507
    direct.abort()
    assert client.post("/api/upload", params={"name": "c"}, content=b"x" * 100, headers=H).status_code == 200


def test_concurrent_uploads_same_name_never_overwrite(client):
    sources = [f"content-{i}".encode() * 1000 for i in range(8)]
    ups = [storage.begin_upload("", "x.txt", len(s)) for s in sources]
    for up, s in zip(ups, sources):
        up.write(s)
    results, barrier = [], threading.Barrier(len(ups))

    def commit(up):
        barrier.wait()
        results.append(up.commit()[0])

    threads = [threading.Thread(target=commit, args=(u,)) for u in ups]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(set(results)) == 8
    found = sorted((STORAGE_DIR / r).read_bytes() for r in results)
    assert found == sorted(sources)


# ------ [RESUMABLE UPLOAD] ------
# Chunks, wrong offsets, cancellation and expiry.
def test_resumable_upload_full_flow(client):
    data = os.urandom(3000)
    r = client.post("/api/uploads", json={"path": "", "name": "video.mp4", "size": len(data)}, headers=H)
    up = r.json()
    assert r.status_code == 200 and up["offset"] == 0 and up["chunk"] > 0
    uid = up["id"]
    assert client.put(f"/api/uploads/{uid}", params={"offset": 0}, content=data[:1000], headers=H).json()["offset"] == 1000
    assert client.get(f"/api/uploads/{uid}").json()["offset"] == 1000
    r = client.put(f"/api/uploads/{uid}", params={"offset": 0}, content=data[:1000], headers=H)
    assert r.status_code == 409 and r.json()["detail"] == "offset=1000"
    assert client.put(f"/api/uploads/{uid}", params={"offset": 1000}, content=data[1000:2000], headers=H).json()["done"] is False
    r = client.put(f"/api/uploads/{uid}", params={"offset": 2000}, content=data[2000:], headers=H).json()
    assert r["done"] and r["path"] == "video.mp4"
    assert (STORAGE_DIR / "video.mp4").read_bytes() == data
    assert not list(UPLOADS_DIR.iterdir())
    assert client.get(f"/api/uploads/{uid}").status_code == 404


def test_resumable_rejects_overflow_and_cancel(client):
    uid = client.post("/api/uploads", json={"name": "a.bin", "size": 10}, headers=H).json()["id"]
    r = client.put(f"/api/uploads/{uid}", params={"offset": 0}, content=b"x" * 11, headers=H)
    assert r.status_code == 400
    assert client.get(f"/api/uploads/{uid}").json()["offset"] == 0
    assert client.delete(f"/api/uploads/{uid}", headers=H).status_code == 200
    assert not list(UPLOADS_DIR.iterdir())


def test_resumable_disk_full_is_clear_507(client, monkeypatch):
    uid = client.post("/api/uploads", json={"name": "a.bin", "size": 10}, headers=H).json()["id"]
    monkeypatch.setattr(storage, "DISK_RESERVE", 10**18)
    r = client.put(f"/api/uploads/{uid}", params={"offset": 0}, content=b"x" * 10, headers=H)
    assert r.status_code == 507 and "Disk full" in r.json()["detail"]
    r = client.post("/api/uploads", json={"name": "b.bin", "size": 10}, headers=H)
    assert r.status_code == 507


def test_resumable_validation(client):
    assert client.post("/api/uploads", json={"name": "../x", "size": -1}, headers=H).status_code == 400
    assert client.post("/api/uploads", json={"path": "../", "name": "x", "size": 1}, headers=H).status_code == 400
    assert client.get("/api/uploads/../../etc").status_code == 404
    assert client.get("/api/uploads/" + "0" * 32).status_code == 404
    assert client.put("/api/uploads/" + "0" * 32, params={"offset": 0}, content=b"x").status_code == 403


def test_resumable_purge_old(client):
    uid = client.post("/api/uploads", json={"name": "a.bin", "size": 10}, headers=H).json()["id"]
    old = time.time() - 3 * 86400
    for p in UPLOADS_DIR.iterdir():
        os.utime(p, (old, old))
    assert storage.purge_uploads() == 1
    assert client.get(f"/api/uploads/{uid}").status_code == 404


def test_empty_file_resumable(client):
    r = client.post("/api/uploads", json={"name": "empty.txt", "size": 0}, headers=H).json()
    r = client.put(f"/api/uploads/{r['id']}", params={"offset": 0}, content=b"", headers=H).json()
    assert r["done"] and (STORAGE_DIR / "empty.txt").read_bytes() == b""


# ------ [FOLDERS, RENAME AND MOVE] ------
# Conflicts and rollback when a move fails halfway.
def test_mkdir_and_conflict(client):
    assert client.post("/api/folders", json={"name": "a"}, headers=H).json() == {"path": "a"}
    assert client.post("/api/folders", json={"name": "a"}, headers=H).status_code == 409
    assert client.post("/api/folders", json={"path": "a", "name": "b"}, headers=H).json() == {"path": "a/b"}


def test_rename(client):
    put_file("a.txt")
    put_file("b.txt")
    assert client.post("/api/rename", json={"path": "a.txt", "new_name": "b.txt"}, headers=H).status_code == 409
    assert client.post("/api/rename", json={"path": "a.txt", "new_name": "c.txt"}, headers=H).json() == {"path": "c.txt"}
    assert client.post("/api/rename", json={"path": "c.txt", "new_name": "C.txt"}, headers=H).json() == {"path": "C.txt"}
    assert "C.txt" in names(client)
    assert client.post("/api/rename", json={"path": "", "new_name": "x"}, headers=H).status_code == 400
    assert client.post("/api/rename", json={"path": "missing", "new_name": "x"}, headers=H).status_code == 404
    put_file("dir/x.txt")
    assert client.post("/api/rename", json={"path": "dir", "new_name": "dir2"}, headers=H).json() == {"path": "dir2"}
    assert names(client, "dir2") == ["x.txt"]


def test_move_all_or_nothing(client):
    put_file("a.txt")
    put_file("b.txt")
    put_file("dest/b.txt")
    r = client.post("/api/move", json={"paths": ["a.txt", "b.txt"], "dest": "dest"}, headers=H)
    assert r.status_code == 409
    assert names(client) == ["a.txt", "b.txt", "dest"]
    r = client.post("/api/move", json={"paths": ["a.txt"], "dest": "dest"}, headers=H)
    assert r.json() == {"moved": 1} and names(client, "dest") == ["a.txt", "b.txt"]


def test_move_rollback_when_race_mid_way(client, monkeypatch):
    put_file("a.txt")
    put_file("b.txt")
    put_file("dest/.keep")
    real = storage._place_exclusive
    calls = []

    def flaky(src, dest):
        calls.append(src.name)
        if src.name == "b.txt" and len(calls) == 2:
            return False
        return real(src, dest)

    monkeypatch.setattr(storage, "_place_exclusive", flaky)
    r = client.post("/api/move", json={"paths": ["a.txt", "b.txt"], "dest": "dest"}, headers=H)
    assert r.status_code == 409
    assert names(client) == ["a.txt", "b.txt", "dest"]


def test_move_into_itself_rejected(client):
    put_file("a/b/c.txt")
    assert client.post("/api/move", json={"paths": ["a"], "dest": "a/b"}, headers=H).status_code == 400
    assert client.post("/api/move", json={"paths": [""], "dest": "a"}, headers=H).status_code == 400


# ------ [TRASH] ------
# Restore, delete forever and expiry.
def test_trash_restore_into_deleted_folder(client):
    put_file("f/doc.txt", b"important!")
    item = client.post("/api/trash", json={"paths": ["f/doc.txt"]}, headers=H).json()[0]
    assert item["from_dir"] == "f" and item["size"] == 10
    client.post("/api/trash", json={"paths": ["f"]}, headers=H)
    assert names(client) == []
    listing = client.get("/api/trash").json()
    assert len(listing) == 2 and all("expires_at" in i for i in listing)
    assert client.post(f"/api/trash/{item['id']}/restore", headers=H).json() == {"path": "f/doc.txt"}
    assert (STORAGE_DIR / "f" / "doc.txt").read_bytes() == b"important!"


def test_restore_never_overwrites(client):
    put_file("a.txt", b"old")
    item = client.post("/api/trash", json={"paths": ["a.txt"]}, headers=H).json()[0]
    put_file("a.txt", b"new")
    assert client.post(f"/api/trash/{item['id']}/restore", headers=H).json() == {"path": "a (1).txt"}
    assert (STORAGE_DIR / "a.txt").read_bytes() == b"new"


def test_delete_forever_and_empty(client):
    put_file("a.txt")
    put_file("b.txt")
    items = client.post("/api/trash", json={"paths": ["a.txt", "b.txt"]}, headers=H).json()
    assert client.delete(f"/api/trash/{items[0]['id']}", headers=H).json() == {"deleted": 1}
    assert len(client.get("/api/trash").json()) == 1
    assert client.delete("/api/trash/missing", headers=H).status_code == 404
    assert client.delete("/api/trash", headers=H).json() == {"deleted": 1}
    assert not list(TRASH_DIR.iterdir())


def test_trash_expiry(client):
    put_file("old.txt")
    put_file("new.txt")
    old, new = client.post("/api/trash", json={"paths": ["old.txt", "new.txt"]}, headers=H).json()
    from backend import db
    with db.connect() as c:
        c.execute("UPDATE trash SET deleted_at = ? WHERE id = ?", (int((time.time() - 31 * 86400) * 1000), old["id"]))
    purged = storage.purge_trash(30)
    assert [p["id"] for p in purged] == [old["id"]]
    assert [i["id"] for i in client.get("/api/trash").json()] == [new["id"]]
    assert not (TRASH_DIR / old["id"]).exists()
    assert storage.purge_trash(0) == []


def test_cannot_trash_root(client):
    assert client.post("/api/trash", json={"paths": [""]}, headers=H).status_code == 400


# ------ [DOWNLOADS AND PREVIEWS] ------
# Ranges, streamed ZIP and types that may be shown inline.
def test_download_and_range(client):
    put_file("v.mp4", bytes(range(256)) * 10)
    r = client.get("/api/download", params={"path": "v.mp4"})
    assert r.status_code == 200 and len(r.content) == 2560 and "attachment" in r.headers["content-disposition"]
    r = client.get("/api/raw", params={"path": "v.mp4"}, headers={"Range": "bytes=10-19"})
    assert r.status_code == 206 and r.content == bytes(range(10, 20))
    assert client.get("/api/download", params={"path": "missing"}).status_code == 404


def test_archive_streaming_zip(client):
    put_file("album/a.jpg", b"A" * 5000)
    put_file("album/sub/b.jpg", b"B" * 3)
    (STORAGE_DIR / "album" / "empty").mkdir()
    put_file("loose.txt", b"txt")
    r = client.get("/api/archive", params={"dir": "", "names": ["album", "loose.txt"]})
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    assert "content-length" not in r.headers
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert z.testzip() is None
    assert sorted(z.namelist()) == ["album/a.jpg", "album/empty/", "album/sub/b.jpg", "loose.txt"]
    assert z.read("album/a.jpg") == b"A" * 5000
    assert all(i.compress_type == zipfile.ZIP_STORED for i in z.infolist())
    assert not list(TMP_DIR.glob("*.zip"))


def test_archive_single_item_name_and_errors(client):
    put_file("año/x.txt")
    r = client.get("/api/archive", params={"dir": "", "names": ["año"]})
    assert "filename*=utf-8''a%C3%B1o.zip" in r.headers["content-disposition"]
    assert client.get("/api/archive", params={"dir": "", "names": ["missing"]}).status_code == 404
    assert client.get("/api/archive", params={"dir": "", "names": [".mycloud"]}).status_code == 403
    assert client.get("/api/archive", params={"dir": "", "names": ["../x"]}).status_code == 400


def test_raw_only_safe_types(client):
    put_file("a.png", b"\x89PNG")
    put_file("a.html", b"<script>alert(1)</script>")
    put_file("a.svg", b"<svg onload=alert(1)>")
    put_file("a.pdf", b"%PDF")
    r = client.get("/api/raw", params={"path": "a.png"})
    assert r.status_code == 200 and r.headers["content-security-policy"] == "sandbox"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert client.get("/api/raw", params={"path": "a.html"}).status_code == 415
    assert client.get("/api/raw", params={"path": "a.svg"}).status_code == 415
    assert client.get("/api/raw", params={"path": "a.pdf"}).status_code == 200


def test_text_preview(client):
    put_file("a.txt", "ñandú".encode() + b"x" * 70000)
    put_file("b.bin", b"\x00\x01")
    r = client.get("/api/text", params={"path": "a.txt"}).json()
    assert r["truncated"] and r["text"].startswith("ñandú") and len(r["text"].encode()) <= 64 * 1024
    assert client.get("/api/text", params={"path": "b.bin"}).status_code == 415


# ------ [THUMBNAILS] ------
# Size, cache, errors and clean-up.
def _png(w, h, color=(255, 106, 0)):
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, "PNG")
    return buf.getvalue()


def test_thumbnail_generated_cached_and_resized(client):
    from PIL import Image
    put_file("photos/large.png", _png(3000, 2000))
    r = client.get("/api/thumb", params={"path": "photos/large.png", "size": 256})
    assert r.status_code == 200 and r.headers["content-type"] == "image/webp"
    assert r.headers["cache-control"] == "no-store"
    im = Image.open(io.BytesIO(r.content))
    assert im.size == (256, 171)
    r2 = client.get("/api/thumb", params={"path": "photos/large.png", "size": 1280, "v": "123"})
    assert Image.open(io.BytesIO(r2.content)).size == (1280, 853)
    assert r2.headers["cache-control"] == "private, max-age=86400"
    cached = list(storage.STORAGE_DIR.joinpath(".mycloud", "thumbs").glob("*/*.webp"))
    assert len(cached) >= 2
    time.sleep(0.01)
    put_file("photos/large.png", _png(100, 400))
    os.utime(STORAGE_DIR / "photos" / "large.png", (time.time() + 5, time.time() + 5))
    r3 = client.get("/api/thumb", params={"path": "photos/large.png", "size": 256})
    assert Image.open(io.BytesIO(r3.content)).size == (64, 256)


def test_thumbnail_errors(client):
    put_file("x.svg", b"<svg/>")
    put_file("broken.jpg", b"this is not a jpeg")
    put_file("ok.png", _png(10, 10))
    assert client.get("/api/thumb", params={"path": "x.svg"}).status_code == 415
    assert client.get("/api/thumb", params={"path": "broken.jpg"}).status_code == 415
    assert client.get("/api/thumb", params={"path": "ok.png", "size": 999}).status_code == 400
    assert client.get("/api/thumb", params={"path": "../x.png"}).status_code == 400
    assert client.get("/api/thumb", params={"path": "ok.png"}).status_code == 200


def test_thumbnail_rejects_bombs_and_disguised_files(client):
    Image = pytest.importorskip("PIL.Image")
    Image.new("1", (8000, 8000)).save(put_file("bomb.png"), "PNG")
    Image.new("L", (8000, 8000)).save(put_file("photo.jpg"), "JPEG")
    Image.new("L", (10, 10)).save(put_file("fake.png"), "PPM")
    assert client.get("/api/thumb", params={"path": "bomb.png"}).status_code == 415
    assert client.get("/api/thumb", params={"path": "photo.jpg"}).status_code == 200
    assert client.get("/api/thumb", params={"path": "fake.png"}).status_code == 415


def test_thumbnail_purge(client):
    from backend import thumbs
    put_file("ok.png", _png(10, 10))
    client.get("/api/thumb", params={"path": "ok.png"})
    old = time.time() - 60 * 86400
    for f in STORAGE_DIR.joinpath(".mycloud", "thumbs").glob("*/*.webp"):
        os.utime(f, (old, old))
    assert thumbs.purge(30) >= 1


# ------ [FILE SYSTEMS WITHOUT HARD LINKS] ------
# Exclusive placement still works on exFAT or FAT disks.
def test_place_without_hardlinks_fallback(client, monkeypatch):
    import errno

    def no_link(*a, **k):
        raise OSError(errno.EPERM, "no hard links")

    monkeypatch.setattr(storage.os, "link", no_link)
    for i in range(3):
        assert client.post("/api/upload", params={"name": "a.txt"}, content=str(i).encode(), headers=H).status_code == 200
    assert names(client) == ["a (1).txt", "a (2).txt", "a.txt"]
    assert (STORAGE_DIR / "a (2).txt").read_bytes() == b"2"
    put_file("b.txt")
    assert client.post("/api/rename", json={"path": "b.txt", "new_name": "a.txt"}, headers=H).status_code == 409


def test_move_and_restore_folders(client):
    put_file("d1/sub/x.txt", b"x")
    put_file("dest/.keep")
    assert client.post("/api/move", json={"paths": ["d1"], "dest": "dest"}, headers=H).json() == {"moved": 1}
    assert names(client, "dest/d1/sub") == ["x.txt"]
    item = client.post("/api/trash", json={"paths": ["dest/d1"]}, headers=H).json()[0]
    put_file("dest/d1/other.txt")
    assert client.post(f"/api/trash/{item['id']}/restore", headers=H).json() == {"path": "dest/d1 (1)"}
    assert names(client, "dest/d1 (1)/sub") == ["x.txt"]
