# ------ [FOLDER SIZES] ------
# Adds up folder sizes in a background thread and caches the result, so listing a folder never waits for a
# full disk walk.
import os
import queue
import threading
from pathlib import Path

from .config import RESERVED, STORAGE_DIR, TRASH_DIR
from .hub import hub

# ------ [CACHE STATE] ------
# The generation counter grows with every change; a result computed before a change is not cached.
TRASH_KEY = ":trash"

_cache: dict[str, int] = {}
_lock = threading.Lock()
_gen = 0
_queue: "queue.Queue[str]" = queue.Queue()
_pending: set[str] = set()
_thread: threading.Thread | None = None


# ------ [QUERY AND INVALIDATION] ------
# A change drops the size of the path, its parents and its children.
def _parent(rel: str) -> str | None:
    if rel in ("", TRASH_KEY):
        return None
    return rel.rsplit("/", 1)[0] if "/" in rel else ""


def get(rel: str, compute: bool = True) -> int | None:
    with _lock:
        size = _cache.get(rel)
    if size is None and compute:
        request(rel)
    return size


def request(rel: str):
    with _lock:
        if rel in _pending:
            return
        _pending.add(rel)
    _queue.put(rel)
    _ensure_worker()


def invalidate(*rels: str):
    global _gen
    with _lock:
        _gen += 1
        for rel in rels:
            prefix = f"{rel}/" if rel else ""
            for key in [k for k in _cache if k != TRASH_KEY and (k == rel or k.startswith(prefix))]:
                del _cache[key]
            p = _parent(rel)
            while p is not None:
                _cache.pop(p, None)
                p = _parent(p)


def invalidate_trash():
    global _gen
    with _lock:
        _gen += 1
        _cache.pop(TRASH_KEY, None)


def clear():
    global _gen
    with _lock:
        _gen += 1
        _cache.clear()


# ------ [FORCED REFRESH] ------
# Recalculates everything from time to time to notice changes made outside the application.
_force: set[str] = set()


def refresh():
    with _lock:
        _force.update(("", TRASH_KEY))
    request("")
    request(TRASH_KEY)


# ------ [DISK WALK] ------
# One bottom-up pass gives the size of the folder and of all its subfolders.
def _walk(top: Path, skip_reserved: bool) -> dict[str, int]:
    totals: dict[str, int] = {}
    for root, dirs, files in os.walk(top, topdown=False, onerror=lambda e: None):
        total = 0
        for f in files:
            try:
                total += os.lstat(os.path.join(root, f)).st_size
            except OSError:
                pass
        for d in dirs:
            total += totals.get(os.path.join(root, d), 0)
        totals[root] = total
    if skip_reserved:
        reserved = str(top / RESERVED)
        totals[str(top)] = totals.get(str(top), 0) - totals.get(reserved, 0)
        totals = {k: v for k, v in totals.items() if k != reserved and not k.startswith(reserved + os.sep)}
    return totals


def compute(rel: str) -> int | None:
    with _lock:
        gen = _gen
    if rel == TRASH_KEY:
        top, skip = TRASH_DIR, False
    else:
        top = STORAGE_DIR.joinpath(*[p for p in rel.split("/") if p]) if rel else STORAGE_DIR
        skip = rel == ""
    if not top.is_dir() or top.is_symlink():
        return None
    totals = _walk(top, skip)
    size = totals.get(str(top), 0)
    with _lock:
        if gen != _gen:
            return size
        if rel == TRASH_KEY:
            _cache[TRASH_KEY] = size
        else:
            for path, total in totals.items():
                _cache[Path(path).relative_to(STORAGE_DIR).as_posix() if path != str(STORAGE_DIR) else ""] = total
    return size


# ------ [WORKER] ------
# A single thread serves the queue one folder at a time and announces each result.
def _worker():
    while True:
        rel = _queue.get()
        try:
            with _lock:
                cached = None if rel in _force else _cache.get(rel)
                _force.discard(rel)
            size = cached if cached is not None else compute(rel)
            if size is not None and rel != TRASH_KEY:
                hub.publish({"type": "dirsize", "path": rel, "size": size})
        except Exception as e:
            print(f"// sizes: {rel!r}: {e!r}", flush=True)
        finally:
            with _lock:
                _pending.discard(rel)


def _ensure_worker():
    global _thread
    if _thread is None or not _thread.is_alive():
        _thread = threading.Thread(target=_worker, name="mycloud-sizes", daemon=True)
        _thread.start()


def wait_idle(timeout: float = 10):
    import time
    end = time.time() + timeout
    while time.time() < end:
        with _lock:
            if not _pending:
                return True
        time.sleep(0.02)
    return False
