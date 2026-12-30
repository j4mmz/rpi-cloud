# ------ [API ROUTES] ------
# HTTP and WebSocket endpoints under /api. They check the session, call the storage and record the action.
import asyncio
from urllib.parse import quote, urlparse

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, WebSocket
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from . import activity, auth, storage, thumbs
from .config import COOKIE_NAME
from .hub import hub

router = APIRouter(prefix="/api")

WS_HEARTBEAT = 10


# ------ [REQUEST BODIES] ------
# Expected shape of each JSON body; FastAPI rejects anything else.
class Credentials(BaseModel):
    username: str
    password: str


class PasswordIn(BaseModel):
    current: str
    new: str


class FolderIn(BaseModel):
    path: str = ""
    name: str


class RenameIn(BaseModel):
    path: str
    new_name: str


class MoveIn(BaseModel):
    paths: list[str]
    dest: str = ""


class PathsIn(BaseModel):
    paths: list[str]


class UploadIn(BaseModel):
    path: str = ""
    name: str
    size: int


# ------ [SESSION] ------
# Sign in, sign out and current user. An unknown user takes as long as a wrong password.
def _ip(request: Request) -> str:
    return auth.client_ip(request)


def _check_password(user: str, password: str, ip: str) -> bool:
    try:
        return auth.check_password(user, password, ip)
    except auth.Locked as e:
        raise HTTPException(429, f"Too many attempts. Wait {e.seconds} s", {"Retry-After": str(e.seconds)}) from None


@router.post("/login")
def login(body: Credentials, request: Request, response: Response):
    auth.check_csrf(request)
    ip = _ip(request)
    who = body.username[:40]
    if not _check_password(body.username, body.password, ip):
        activity.add("LOGIN_FAIL", f'ID "{who}" · WRONG CREDENTIALS', user=who, ip=ip)
        raise HTTPException(401, "Wrong credentials")

    token = auth.create_token(body.username, ip, request.headers.get("user-agent", ""))
    auth.set_session_cookie(response, request, token)
    activity.add("LOGIN", "SESSION STARTED", user=body.username, ip=ip)
    return {"user": body.username, "ip": ip}


@router.post("/logout")
def logout(request: Request, response: Response):
    auth.check_csrf(request)
    session = auth.decode_session(request.cookies.get(COOKIE_NAME))
    if session:
        auth.revoke_session(session["sid"])
        activity.add("LOGOUT", "SESSION CLOSED", user=session["user"], ip=_ip(request))
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"status": "ok"}


@router.get("/me")
def me(request: Request, user: str = Depends(auth.current_user)):
    return {"user": user, "ip": _ip(request)}


# ------ [PASSWORD AND SESSIONS] ------
# Password change and management of the sessions opened on other devices.
@router.post("/password")
def change_password(body: PasswordIn, request: Request, response: Response,
                    session: dict = Depends(auth.current_session)):
    user, ip = session["user"], _ip(request)
    if not _check_password(user, body.current, ip):
        activity.add("PASSWD_FAIL", "PASSWORD CHANGE · WRONG CURRENT PASSWORD", user, ip)
        raise HTTPException(403, "The current password is not correct")
    problem = auth.password_problem(body.new, user)
    if problem:
        raise HTTPException(400, problem)
    if body.new == body.current:
        raise HTTPException(400, "The new password is the same as the current one")
    auth.set_password(user, body.new)
    auth.set_session_cookie(response, request, auth.create_token(user, ip, request.headers.get("user-agent", "")))
    activity.add("PASSWD", "PASSWORD CHANGED · OTHER SESSIONS CLOSED", user, ip)
    return {"status": "ok"}


@router.get("/sessions")
def sessions(session: dict = Depends(auth.current_session)):
    return [{**s, "current": s["id"] == session["sid"]} for s in auth.list_sessions(session["user"])]


@router.delete("/sessions/{sid}")
def revoke(sid: str, request: Request, session: dict = Depends(auth.current_session)):
    if not auth.revoke_session(sid, session["user"]):
        raise HTTPException(404, "That session does not exist")
    activity.add("LOGOUT", "REMOTE SESSION CLOSED", session["user"], _ip(request))
    return {"status": "ok"}


@router.delete("/sessions")
def revoke_others(request: Request, session: dict = Depends(auth.current_session)):
    n = auth.revoke_user_sessions(session["user"], keep=session["sid"])
    activity.add("LOGOUT", f"{n} REMOTE SESSION(S) CLOSED", session["user"], _ip(request))
    return {"closed": n}


# ------ [USAGE AND LOG] ------
# Used and free space, and the latest activity.
@router.get("/usage")
def usage(user: str = Depends(auth.current_user)):
    return storage.usage()


@router.get("/log")
def log(limit: int = 100, user: str = Depends(auth.current_user)):
    return activity.recent(limit)


# ------ [FILES AND FOLDERS] ------
# List, create, rename and move.
@router.get("/files")
def list_files(path: str = "", user: str = Depends(auth.current_user)):
    return storage.list_dir(path)


@router.post("/folders")
def create_folder(body: FolderIn, request: Request, user: str = Depends(auth.current_user)):
    rel = storage.make_folder(body.path, body.name)
    activity.add("MKDIR", rel, user, _ip(request))
    return {"path": rel}


@router.post("/rename")
def rename(body: RenameIn, request: Request, user: str = Depends(auth.current_user)):
    old, new = storage.rename(body.path, body.new_name)
    activity.add("RENAME", f"{old} → {new.rsplit('/', 1)[-1]}", user, _ip(request))
    return {"path": new}


@router.post("/move")
def move(body: MoveIn, request: Request, user: str = Depends(auth.current_user)):
    ip = _ip(request)
    moved = storage.move(body.paths, body.dest)
    for old, new in moved:
        activity.add("MOVE", f"{old} → /{new.rsplit('/', 1)[0] if '/' in new else ''}", user, ip)
    return {"moved": len(moved)}


# ------ [DIRECT UPLOAD] ------
# The request body is the raw file, written to disk as it arrives.
def _length(request: Request) -> int:
    return int(request.headers["content-length"])


@router.post("/upload")
async def upload(request: Request, path: str = "", name: str = "", user: str = Depends(auth.current_user)):
    up = await run_in_threadpool(storage.begin_upload, path, name, _length(request))
    try:
        async for chunk in request.stream():
            await run_in_threadpool(up.write, chunk)
        rel, size = await run_in_threadpool(up.commit)
    finally:
        if not up.done:
            up.abort()
    await run_in_threadpool(activity.add, "UPLOAD", f"{rel} · {storage._fmt(size)}", user, _ip(request))
    return {"path": rel, "name": rel.rsplit("/", 1)[-1], "size": size}


# ------ [RESUMABLE UPLOAD] ------
# The file arrives in chunks and can continue after a network failure. A lock allows one chunk at a time per
# upload.
_chunk_locks: dict[str, asyncio.Lock] = {}


@router.post("/uploads")
def create_upload(body: UploadIn, user: str = Depends(auth.current_user)):
    return storage.create_resumable(body.path, body.name, body.size, user)


@router.get("/uploads/{upload_id}")
def upload_status(upload_id: str, user: str = Depends(auth.current_user)):
    return storage.resumable_status(upload_id, user)


@router.put("/uploads/{upload_id}")
async def upload_chunk(upload_id: str, request: Request, offset: int, user: str = Depends(auth.current_user)):
    lock = _chunk_locks.setdefault(upload_id, asyncio.Lock())
    if lock.locked():
        raise HTTPException(409, "A chunk of this upload is already being sent")
    async with lock:
        try:
            chunk = await run_in_threadpool(storage.Chunk, upload_id, user, offset, _length(request))
            try:
                async for data in request.stream():
                    await run_in_threadpool(chunk.write, data)
            except BaseException:
                chunk.close(rollback=True)
                raise
            result = await run_in_threadpool(chunk.finish)
        finally:
            _chunk_locks.pop(upload_id, None)
    if result["done"]:
        await run_in_threadpool(activity.add, "UPLOAD", f"{result['path']} · {storage._fmt(result['size'])}",
                                user, _ip(request))
    return result


@router.delete("/uploads/{upload_id}")
def cancel_upload(upload_id: str, user: str = Depends(auth.current_user)):
    storage.abort_resumable(upload_id, user)
    return {"status": "ok"}


# ------ [DOWNLOAD AND PREVIEW] ------
# Whole files, ZIP archives, inline previews, thumbnails and plain text.
@router.get("/download")
def download(request: Request, path: str, user: str = Depends(auth.current_user)):
    p = storage.file_path(path)
    activity.add("DOWNLOAD", storage.rel_of(p), user, _ip(request))
    return FileResponse(p, filename=p.name)


@router.get("/archive")
def archive(request: Request, dir: str = "", names: list[str] = Query(...), user: str = Depends(auth.current_user)):
    items, filename = storage.prepare_archive(dir, names)
    activity.add("DOWNLOAD", f"{len(names)} item(s) as ZIP · {dir or '/'}", user, _ip(request))
    return StreamingResponse(
        storage.stream_archive(items), media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename*=utf-8''{quote(filename)}"},
    )


@router.get("/raw")
def raw(path: str, user: str = Depends(auth.current_user)):
    p = storage.file_path(path)
    mime = storage.inline_type(p)
    headers = {"X-Content-Type-Options": "nosniff", "Content-Disposition": "inline"}
    if mime != "application/pdf":
        headers["Content-Security-Policy"] = "sandbox"
    return FileResponse(p, media_type=mime, headers=headers)


@router.get("/thumb")
def thumb(path: str, size: int = 256, v: str = "", user: str = Depends(auth.current_user)):
    p = storage.file_path(path)
    out = thumbs.thumbnail(p, size)
    thumbs.touch(out)
    cache = "private, max-age=86400" if v else "no-store"
    return FileResponse(out, media_type="image/webp", headers={
        "Cache-Control": cache, "Content-Security-Policy": "sandbox", "X-Content-Type-Options": "nosniff",
    })


@router.get("/text")
def text(path: str, user: str = Depends(auth.current_user)):
    return storage.read_text(path)


# ------ [TRASH] ------
# Delete, list, restore and delete forever.
@router.post("/trash")
def trash(body: PathsIn, request: Request, user: str = Depends(auth.current_user)):
    ip = _ip(request)
    items = storage.trash(body.paths)
    for it in items:
        activity.add("DELETE", f"{it['from_dir'] + '/' if it['from_dir'] else ''}{it['name']} → trash", user, ip)
    return items


@router.get("/trash")
def list_trash(user: str = Depends(auth.current_user)):
    return storage.list_trash()


@router.post("/trash/{item_id}/restore")
def restore(item_id: str, request: Request, user: str = Depends(auth.current_user)):
    rel = storage.restore(item_id)
    activity.add("RESTORE", rel, user, _ip(request))
    return {"path": rel}


@router.delete("/trash/{item_id}")
def delete_forever(item_id: str, request: Request, user: str = Depends(auth.current_user)):
    item = storage.delete_forever(item_id)
    activity.add("DELETE", f"{item['name']} · DELETED FOREVER", user, _ip(request))
    return {"deleted": 1}


@router.delete("/trash")
def empty_trash(request: Request, user: str = Depends(auth.current_user)):
    n = storage.empty_trash()
    activity.add("DELETE", f"TRASH EMPTIED · {n} items", user, _ip(request))
    return {"deleted": n}


# ------ [LIVE UPDATES] ------
# Pushes log entries and folder sizes. It checks the origin when opening and the session before every message.
@router.websocket("/ws")
async def ws(websocket: WebSocket):
    token = websocket.cookies.get(COOKIE_NAME)
    origin = websocket.headers.get("origin")
    valid = await run_in_threadpool(auth.decode_token, token)
    if valid is None or (origin and urlparse(origin).netloc != auth.public_host(websocket)):
        await websocket.close(code=4401)
        return
    await websocket.accept()
    q = hub.subscribe()
    try:
        await websocket.send_json({"type": "hello"})
        while True:
            try:
                msg = await asyncio.wait_for(q.get(), WS_HEARTBEAT)
            except asyncio.TimeoutError:
                msg = {"type": "ping"}
            if await run_in_threadpool(auth.decode_token, token) is None:
                await websocket.close(code=4401)
                return
            await websocket.send_json(msg)
    except Exception:
        pass
    finally:
        hub.unsubscribe(q)
