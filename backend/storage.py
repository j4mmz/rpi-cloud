# ------ [STORAGE] ------
# Every operation on the user's files. Any path sent by a client goes through resolve() or check_name().
import errno
import json
import mimetypes
import os
import re
import shutil
import threading
import time
import uuid
import zipfile
from pathlib import Path
from typing import Iterator

from fastapi import HTTPException

from . import db, sizes
from .config import (
    DISK_RESERVE, MAX_UPLOAD, QUOTA, RESERVED, RESERVED_DIR, STORAGE_DIR, TMP_DIR, TRASH_DAYS, TRASH_DIR, UPLOAD_CHUNK,
    UPLOAD_EXPIRE_HOURS, UPLOADS_DIR,
)

# ------ [LIMITS AND SAFE TYPES] ------
# Text preview size, copy block and the only types served inline. HTML and SVG are left out on purpose.
TEXT_LIMIT = 64 * 1024
COPY_CHUNK = 1024 * 1024

INLINE_TYPES = ("image/png", "image/jpeg", "image/gif", "image/webp", "image/bmp", "image/avif", "application/pdf")


# ------ [SAFE PATHS] ------
# Rejects parent folders, null bytes, the reserved folder and links that lead outside the storage.
def _split(rel: str) -> list[str]:
    parts = [p for p in rel.replace("\\", "/").split("/") if p not in ("", ".")]
    if any(p == ".." or "\x00" in p for p in parts):
        raise HTTPException(400, "Invalid path")
    if parts and parts[0].casefold() == RESERVED:
        raise HTTPException(403, "Reserved path")
    return parts


def resolve(rel: str) -> Path:
    real = Path(os.path.realpath(STORAGE_DIR.joinpath(*_split(rel))))
    if real != STORAGE_DIR and STORAGE_DIR not in real.parents:
        raise HTTPException(403, "Access denied")
    if real != STORAGE_DIR and real.relative_to(STORAGE_DIR).parts[0].casefold() == RESERVED:
        raise HTTPException(403, "Reserved path")
    return real


def rel_of(path: Path) -> str:
    return "" if path == STORAGE_DIR else path.relative_to(STORAGE_DIR).as_posix()


# ------ [NAMES] ------
# Valid file names, and "name (1).ext" when the name is already taken.
def check_name(name: str) -> str:
    name = (name or "").strip()
    if not name or name in (".", "..") or any(c in name for c in "/\\\x00") or len(name.encode()) > 255:
        raise HTTPException(400, "Invalid name")
    return name


def _check_target(parent: Path, name: str):
    if parent == STORAGE_DIR and name.casefold() == RESERVED:
        raise HTTPException(400, "Reserved name")


def _candidates(name: str) -> Iterator[str]:
    yield name
    stem, ext = os.path.splitext(name)
    k = 1
    while True:
        yield f"{stem} ({k}){ext}"
        k += 1


def unique_name(directory: Path, name: str) -> str:
    for cand in _candidates(name):
        if not os.path.lexists(directory / cand):
            return cand
    raise AssertionError


# ------ [EXISTENCE CHECKS] ------
# Turn a missing file or folder into a 404.
def _must_exist(path: Path) -> Path:
    if not os.path.lexists(path):
        raise HTTPException(404, "Not found")
    return path


def _dir(rel: str) -> Path:
    d = resolve(rel)
    if not d.is_dir():
        raise HTTPException(404, "Folder not found")
    return d


# ------ [EXCLUSIVE PLACEMENT] ------
# Puts a file or folder in its place without ever overwriting another one, even if two requests race for the
# name.
def _place_exclusive(src: Path, dest: Path) -> bool:
    if os.path.isdir(src) and not os.path.islink(src):
        try:
            os.mkdir(dest)
        except FileExistsError:
            return False
        try:
            os.rename(src, dest)
            return True
        except OSError as e:
            os.rmdir(dest)
            if e.errno == errno.EXDEV:
                shutil.move(str(src), str(dest))
                return True
        try:
            os.rename(src, dest)
        except FileExistsError:
            return False
        return True
    try:
        os.link(src, dest, follow_symlinks=False)
    except FileExistsError:
        return False
    except (OSError, NotImplementedError):
        try:
            fd = os.open(dest, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except FileExistsError:
            return False
        os.close(fd)
        try:
            os.replace(src, dest)
        except OSError as e:
            if e.errno != errno.EXDEV:
                os.unlink(dest)
                raise
            shutil.move(str(src), str(dest))
        return True
    os.unlink(src)
    return True


def place(src: Path, dest_dir: Path, name: str, unique: bool = True) -> Path:
    for cand in _candidates(name):
        if _place_exclusive(src, dest_dir / cand):
            return dest_dir / cand
        if not unique:
            raise HTTPException(409, f'"{name}" already exists in the destination')
    raise AssertionError


# ------ [LISTING AND READING] ------
# Folder contents, files to serve and the first part of a text file.
def list_dir(rel: str) -> list[dict]:
    d = _dir(rel)
    out = []
    with os.scandir(d) as it:
        for e in it:
            if d == STORAGE_DIR and e.name == RESERVED:
                continue
            if e.is_symlink():
                target = Path(os.path.realpath(e.path))
                if target != STORAGE_DIR and STORAGE_DIR not in target.parents:
                    continue
                if target == RESERVED_DIR or RESERVED_DIR in target.parents:
                    continue
            try:
                st = e.stat()
                is_dir = e.is_dir()
                count = len(os.listdir(e.path)) if is_dir else 0
            except OSError:
                continue
            child = rel_of(d / e.name)
            out.append({
                "name": e.name,
                "is_dir": is_dir,
                "size": 0 if is_dir else st.st_size,
                "mtime": int(st.st_mtime * 1000),
                "count": count,
                "tree_size": (None if e.is_symlink() else sizes.get(child)) if is_dir else None,
            })
    return out


def file_path(rel: str) -> Path:
    p = resolve(rel)
    if not p.is_file():
        raise HTTPException(404, "File not found")
    return p


def inline_type(p: Path) -> str:
    mime = mimetypes.guess_type(p.name)[0] or ""
    if mime in INLINE_TYPES or mime.startswith(("video/", "audio/")):
        return mime
    raise HTTPException(415, "No preview for this type")


def read_text(rel: str) -> dict:
    p = file_path(rel)
    with open(p, "rb") as f:
        data = f.read(TEXT_LIMIT + 1)
    if b"\x00" in data:
        raise HTTPException(415, "Binary file")
    return {"text": data[:TEXT_LIMIT].decode("utf-8", errors="replace"), "truncated": len(data) > TEXT_LIMIT}


# ------ [DISK SPACE] ------
# Usage summary, and the checks made before accepting an upload: maximum size, free disk and quota. Uploads that
# are still arriving count with their full size, so several at once cannot go over the limit together.
_arriving: dict[str, "Upload"] = {}


def _reserved() -> tuple[int, int]:
    active = list(_arriving.values())
    total = sum(u.limit for u in active)
    missing = sum(max(0, u.limit - u.size) for u in active)
    for meta_p in UPLOADS_DIR.glob("*.json"):
        try:
            size = json.loads(meta_p.read_text(encoding="utf-8"))["size"]
            missing += max(0, size - meta_p.with_suffix(".part").stat().st_size)
            total += size
        except (OSError, ValueError, KeyError):
            continue
    return total, missing


def usage() -> dict:
    disk = shutil.disk_usage(STORAGE_DIR)
    files = sizes.get("")
    trash = sizes.get(sizes.TRASH_KEY)
    return {
        "files": files,
        "trash": trash,
        "quota": QUOTA or None,
        "max_upload": MAX_UPLOAD or None,
        "disk_free": max(0, disk.free - DISK_RESERVE),
        "disk_total": disk.total,
    }


def check_space(incoming: int):
    if MAX_UPLOAD and incoming > MAX_UPLOAD:
        raise HTTPException(413, f"The file exceeds the maximum allowed size ({_fmt(MAX_UPLOAD)})")
    total, missing = _reserved()
    if incoming + missing > shutil.disk_usage(STORAGE_DIR).free - DISK_RESERVE:
        raise HTTPException(507, "Disk full: not enough space for this file")
    if QUOTA:
        used = sizes.get("", compute=False)
        if used is None:
            used = sizes.compute("") or 0
        trash = sizes.get(sizes.TRASH_KEY, compute=False)
        if trash is None:
            trash = sizes.compute(sizes.TRASH_KEY) or 0
        if used + trash + total + incoming > QUOTA:
            raise HTTPException(507, f"Quota exceeded ({_fmt(QUOTA)}). Empty the trash or delete files")


def _disk_full(e: OSError) -> HTTPException | None:
    if e.errno in (errno.ENOSPC, getattr(errno, "EDQUOT", -1)):
        return HTTPException(507, "Disk full: the upload has been stopped")
    return None


# ------ [DIRECT UPLOAD] ------
# Writes to a temporary file and moves it to its final place only when it is complete.
class Upload:
    def __init__(self, dest_dir: Path, name: str, limit: int):
        self.dest_dir = dest_dir
        self.name = name
        self.limit = limit
        self.tmp = TMP_DIR / f"{uuid.uuid4().hex}.part"
        self.file = open(self.tmp, "wb")
        self.size = 0
        self.done = False
        self._next_check = 64 * 1024 * 1024
        _arriving[self.tmp.name] = self

    def write(self, chunk: bytes):
        if self.size + len(chunk) > self.limit:
            self.abort()
            raise HTTPException(400, "The body is longer than announced")
        if self.size >= self._next_check:
            self._next_check += 64 * 1024 * 1024
            if shutil.disk_usage(STORAGE_DIR).free - len(chunk) < DISK_RESERVE:
                self.abort()
                raise HTTPException(507, "Disk full: the upload has been stopped")
        try:
            self.file.write(chunk)
        except OSError as e:
            self.abort()
            raise (_disk_full(e) or e) from e
        self.size += len(chunk)

    def commit(self) -> tuple[str, int]:
        self.file.close()
        final = place(self.tmp, self.dest_dir, self.name)
        self.done = True
        _arriving.pop(self.tmp.name, None)
        sizes.invalidate(rel_of(final))
        return rel_of(final), self.size

    def abort(self):
        self.done = True
        _arriving.pop(self.tmp.name, None)
        try:
            self.file.close()
        finally:
            self.tmp.unlink(missing_ok=True)


def _upload_target(rel_dir: str, filename: str) -> tuple[Path, str]:
    dest = _dir(rel_dir)
    name = check_name(os.path.basename((filename or "").replace("\\", "/")))
    _check_target(dest, name)
    return dest, name


_space_lock = threading.Lock()


def begin_upload(rel_dir: str, filename: str, length: int) -> Upload:
    dest, name = _upload_target(rel_dir, filename)
    with _space_lock:
        check_space(length)
        return Upload(dest, name, length)


# ------ [RESUMABLE UPLOAD] ------
# Each upload is a JSON description plus a partial file. The offset must match what is already on disk.
_ID = re.compile(r"^[0-9a-f]{32}$")


def _up_paths(upload_id: str) -> tuple[Path, Path]:
    if not _ID.match(upload_id or ""):
        raise HTTPException(404, "Upload not found")
    return UPLOADS_DIR / f"{upload_id}.json", UPLOADS_DIR / f"{upload_id}.part"


def _up_meta(upload_id: str, user: str) -> tuple[dict, Path]:
    meta_p, part = _up_paths(upload_id)
    try:
        meta = json.loads(meta_p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise HTTPException(404, "Upload not found or expired") from None
    if meta["user"] != user or not part.exists():
        raise HTTPException(404, "Upload not found or expired")
    return meta, part


def create_resumable(rel_dir: str, filename: str, size: int, user: str) -> dict:
    if size < 0:
        raise HTTPException(400, "Invalid size")
    dest, name = _upload_target(rel_dir, filename)
    upload_id = uuid.uuid4().hex
    meta_p, part = _up_paths(upload_id)
    meta = {"id": upload_id, "dir": rel_of(dest), "name": name, "size": size, "user": user, "created": int(time.time())}
    with _space_lock:
        check_space(size)
        part.touch()
        meta_p.write_text(json.dumps(meta), encoding="utf-8")
    return {"id": upload_id, "offset": 0, "size": size, "chunk": UPLOAD_CHUNK}


def resumable_status(upload_id: str, user: str) -> dict:
    meta, part = _up_meta(upload_id, user)
    return {"id": upload_id, "offset": part.stat().st_size, "size": meta["size"], "name": meta["name"],
            "dir": meta["dir"], "chunk": UPLOAD_CHUNK}


# ------ [CHUNKS] ------
# An interrupted chunk is cut off, so the partial file always ends at a known offset.
class Chunk:

    def __init__(self, upload_id: str, user: str, offset: int, length: int):
        self.meta, self.part = _up_meta(upload_id, user)
        current = self.part.stat().st_size
        if offset != current:
            raise HTTPException(409, f"offset={current}")
        self.left = self.meta["size"] - current
        if length > self.left:
            raise HTTPException(400, "The chunk exceeds the announced size")
        if length > shutil.disk_usage(STORAGE_DIR).free - DISK_RESERVE:
            raise HTTPException(507, "Disk full: the upload has been stopped")
        self.file = open(self.part, "ab")
        self.start = current
        self.written = 0

    def write(self, data: bytes):
        if self.written + len(data) > self.left:
            self.close(rollback=True)
            raise HTTPException(400, "The chunk exceeds the announced size")
        try:
            self.file.write(data)
        except OSError as e:
            self.close(rollback=True)
            raise (_disk_full(e) or e) from e
        self.written += len(data)

    def close(self, rollback: bool = False):
        if self.file.closed:
            return
        if rollback:
            self.file.truncate(self.start)
        self.file.close()

    def finish(self) -> dict:
        self.close()
        offset = self.start + self.written
        if offset < self.meta["size"]:
            return {"offset": offset, "size": self.meta["size"], "done": False}
        dest = _dir(self.meta["dir"])
        final = place(self.part, dest, self.meta["name"])
        _up_paths(self.meta["id"])[0].unlink(missing_ok=True)
        sizes.invalidate(rel_of(final))
        return {"offset": offset, "size": self.meta["size"], "done": True, "path": rel_of(final), "name": final.name}


# ------ [UPLOAD CLEAN-UP] ------
# Cancels an upload, or removes those abandoned for two days.
def abort_resumable(upload_id: str, user: str):
    _up_meta(upload_id, user)
    for p in _up_paths(upload_id):
        p.unlink(missing_ok=True)


def purge_uploads(max_age_hours: float = UPLOAD_EXPIRE_HOURS) -> int:
    limit = time.time() - max_age_hours * 3600
    n = 0
    for meta_p in UPLOADS_DIR.glob("*.json"):
        part = meta_p.with_suffix(".part")
        try:
            last = max(meta_p.stat().st_mtime, part.stat().st_mtime if part.exists() else 0)
        except OSError:
            continue
        if last < limit:
            meta_p.unlink(missing_ok=True)
            part.unlink(missing_ok=True)
            n += 1
    for part in UPLOADS_DIR.glob("*.part"):
        if not part.with_suffix(".json").exists():
            part.unlink(missing_ok=True)
    return n


# ------ [CREATE, RENAME AND MOVE] ------
# Moving several items is all or nothing: if one fails, the ones already moved go back.
def make_folder(rel_dir: str, name: str) -> str:
    parent = _dir(rel_dir)
    name = check_name(name)
    _check_target(parent, name)
    try:
        (parent / name).mkdir()
    except FileExistsError:
        raise HTTPException(409, "An item with that name already exists") from None
    sizes.invalidate(rel_of(parent / name))
    return rel_of(parent / name)


def rename(rel: str, new_name: str) -> tuple[str, str]:
    src = _must_exist(resolve(rel))
    if src == STORAGE_DIR:
        raise HTTPException(400, "The root folder cannot be renamed")
    new_name = check_name(new_name)
    _check_target(src.parent, new_name)
    target = src.parent / new_name
    if new_name == src.name:
        return rel_of(src), rel_of(target)
    if os.path.lexists(target) and os.path.samestat(os.lstat(src), os.lstat(target)):
        os.rename(src, target)
    elif not _place_exclusive(src, target):
        raise HTTPException(409, "An item with that name already exists")
    sizes.invalidate(rel_of(src), rel_of(target))
    return rel_of(src), rel_of(target)


def move(rels: list[str], dest_rel: str) -> list[tuple[str, str]]:
    dest = _dir(dest_rel)
    srcs = []
    for r in rels:
        s = _must_exist(resolve(r))
        if s == STORAGE_DIR:
            raise HTTPException(400, "The root folder cannot be moved")
        if s == dest or s in dest.parents:
            raise HTTPException(400, f'"{s.name}" cannot be moved into itself')
        if os.path.lexists(dest / s.name):
            raise HTTPException(409, f'"{s.name}" already exists in the destination')
        srcs.append(s)
    moved: list[tuple[Path, Path]] = []
    try:
        for s in srcs:
            target = dest / s.name
            if not _place_exclusive(s, target):
                raise HTTPException(409, f'"{s.name}" already exists in the destination')
            moved.append((s, target))
    except BaseException:
        for s, target in reversed(moved):
            _place_exclusive(target, s)
        raise
    finally:
        sizes.invalidate(*[rel_of(s) for s in srcs], *[rel_of(t) for _, t in moved])
    return [(rel_of(s), rel_of(t)) for s, t in moved]


# ------ [TRASH] ------
# A deleted item moves to its own folder inside the reserved one, and SQLite remembers where it came from.
def trash(rels: list[str]) -> list[dict]:
    items = []
    for r in rels:
        src = _must_exist(resolve(r))
        if src == STORAGE_DIR:
            raise HTTPException(400, "The root folder cannot be deleted")
        is_dir = src.is_dir()
        item = {
            "id": uuid.uuid4().hex,
            "name": src.name,
            "from_dir": rel_of(src.parent),
            "is_dir": is_dir,
            "size": (sizes.get(rel_of(src), compute=False) or 0) if is_dir else src.stat().st_size,
            "deleted_at": int(time.time() * 1000),
        }
        slot = TRASH_DIR / item["id"]
        slot.mkdir()
        os.rename(src, slot / src.name)
        with db.connect() as c:
            c.execute("INSERT INTO trash VALUES (:id, :name, :from_dir, :is_dir, :size, :deleted_at)", item)
        sizes.invalidate(rel_of(src))
        items.append(item)
    sizes.invalidate_trash()
    return items


def list_trash() -> list[dict]:
    with db.connect() as c:
        rows = c.execute("SELECT * FROM trash ORDER BY deleted_at DESC").fetchall()
    out = []
    for r in rows:
        item = {**dict(r), "is_dir": bool(r["is_dir"])}
        if TRASH_DAYS:
            item["expires_at"] = int(r["deleted_at"] + TRASH_DAYS * 86400 * 1000)
        out.append(item)
    return out


# ------ [RESTORE AND DELETE FOREVER] ------
# Restoring recreates the original folder if needed and never overwrites.
def _forget(item_id: str):
    shutil.rmtree(TRASH_DIR / item_id, ignore_errors=True)
    with db.connect() as c:
        c.execute("DELETE FROM trash WHERE id = ?", (item_id,))


def restore(item_id: str) -> str:
    with db.connect() as c:
        row = c.execute("SELECT * FROM trash WHERE id = ?", (item_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "It is not in the trash")
    slot = TRASH_DIR / row["id"]
    src = slot / row["name"]
    if not os.path.lexists(src):
        _forget(item_id)
        raise HTTPException(404, "The file no longer exists in the trash")
    dest_dir = resolve(row["from_dir"])
    dest_dir.mkdir(parents=True, exist_ok=True)
    final = place(src, dest_dir, row["name"])
    _forget(item_id)
    sizes.invalidate(rel_of(final))
    sizes.invalidate_trash()
    return rel_of(final)


def delete_forever(item_id: str) -> dict:
    with db.connect() as c:
        row = c.execute("SELECT * FROM trash WHERE id = ?", (item_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "It is not in the trash")
    _forget(item_id)
    sizes.invalidate_trash()
    return dict(row)


def empty_trash() -> int:
    with db.connect() as c:
        n = c.execute("SELECT COUNT(*) FROM trash").fetchone()[0]
        c.execute("DELETE FROM trash")
    for slot in TRASH_DIR.iterdir():
        shutil.rmtree(slot, ignore_errors=True)
    sizes.invalidate_trash()
    return n


def purge_trash(days: float = TRASH_DAYS) -> list[dict]:
    if not days:
        return []
    limit = int((time.time() - days * 86400) * 1000)
    with db.connect() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM trash WHERE deleted_at < ?", (limit,)).fetchall()]
    for r in rows:
        _forget(r["id"])
    with db.connect() as c:
        known = {r[0] for r in c.execute("SELECT id FROM trash").fetchall()}
    for slot in TRASH_DIR.iterdir():
        try:
            if slot.name not in known and time.time() - slot.stat().st_mtime > 86400:
                shutil.rmtree(slot, ignore_errors=True)
        except OSError:
            pass
    if rows:
        sizes.invalidate_trash()
    return rows


# ------ [STREAMED ZIP] ------
# Builds the archive while it is being sent, without compression or temporary files.
class _Sink:

    def __init__(self):
        self.buf = bytearray()
        self.pos = 0

    def write(self, b) -> int:
        self.buf += b
        self.pos += len(b)
        return len(b)

    def tell(self) -> int:
        return self.pos

    def flush(self):
        pass

    def take(self) -> bytes:
        out = bytes(self.buf)
        self.buf.clear()
        return out


def prepare_archive(dir_rel: str, names: list[str]) -> tuple[list[tuple[Path, str]], str]:
    base = _dir(dir_rel)
    if not names:
        raise HTTPException(400, "There is nothing to archive")
    items = []
    for name in names:
        name = check_name(name)
        items.append((_must_exist(resolve(f"{dir_rel}/{name}")), name))
    label = names[0] if len(names) == 1 else (base.name or "mycloud")
    return items, f"{label}.zip"


def _entries(items: list[tuple[Path, str]]) -> Iterator[tuple[Path, str, bool]]:
    for p, name in items:
        if p.is_file():
            yield p, name, False
            continue
        for root, dirs, files in os.walk(p):
            dirs.sort()
            root_p = Path(root)
            arc_root = Path(name, root_p.relative_to(p)).as_posix() if root_p != p else name
            if not dirs and not files:
                yield root_p, arc_root + "/", True
            for f in sorted(files):
                fp = root_p / f
                if not fp.is_symlink():
                    yield fp, f"{arc_root}/{f}", False


def stream_archive(items: list[tuple[Path, str]]) -> Iterator[bytes]:
    sink = _Sink()
    with zipfile.ZipFile(sink, "w", zipfile.ZIP_STORED, allowZip64=True) as z:
        for path, arcname, is_dir in _entries(items):
            try:
                info = zipfile.ZipInfo.from_file(path, arcname)
            except OSError:
                continue
            if is_dir:
                z.writestr(info, b"")
            else:
                info.compress_type = zipfile.ZIP_STORED
                try:
                    with open(path, "rb") as src, z.open(info, "w", force_zip64=True) as dst:
                        while chunk := src.read(COPY_CHUNK):
                            dst.write(chunk)
                            if len(sink.buf) >= COPY_CHUNK:
                                yield sink.take()
                except OSError:
                    continue
            if sink.buf:
                yield sink.take()
    yield sink.take()


# ------ [UTILITIES] ------
# Start-up clean-up of temporary files, and readable sizes.
def cleanup_tmp():
    for f in TMP_DIR.iterdir():
        if f.is_dir():
            shutil.rmtree(f, ignore_errors=True)
        else:
            f.unlink(missing_ok=True)


def _fmt(n: int) -> str:
    v = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if v < 1024 or unit == "TB":
            return f"{v:.0f} {unit}" if unit == "B" else f"{v:.1f} {unit}"
        v /= 1024
    return f"{n} B"
