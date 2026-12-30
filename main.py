# ------ [APPLICATION ENTRY POINT] ------
# Builds the FastAPI app: start-up and shutdown, request limits, security headers, the API and the compiled
# web interface.
import asyncio
import re
import tempfile
import time
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from backend import auth, db, maintenance, routes, sizes, storage
from backend.config import FRONTEND_DIR, MAX_BODY, RATE_LIMIT, TMP_DIR
from backend.hub import hub

# ------ [CONTENT SECURITY POLICY] ------
# The browser may only load resources from this origin. Inline styles are allowed because Svelte transitions
# need them.
CSP = (
    "default-src 'self'; img-src 'self' data: blob:; media-src 'self'; frame-src 'self'; object-src 'self'; "
    "style-src 'self' 'unsafe-inline'; font-src 'self'; connect-src 'self'; base-uri 'none'; "
    "form-action 'self'; frame-ancestors 'self'"
)


# ------ [LIFESPAN] ------
# Prepares the database, the first user and the temporary folders, then runs maintenance until the server
# stops.
@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init()
    auth.ensure_initial_user()
    storage.cleanup_tmp()
    tempfile.tempdir = str(TMP_DIR)
    hub.bind(asyncio.get_running_loop())
    tasks = [asyncio.create_task(maintenance.run())]
    sizes.request("")
    sizes.request(sizes.TRASH_KEY)
    yield
    for t in tasks:
        t.cancel()
    for t in tasks:
        with suppress(asyncio.CancelledError):
            await t


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


# ------ [RATE LIMIT] ------
# Token bucket per client address, applied to /api only. Idle buckets are dropped so memory stays bounded.
_buckets: dict[str, list[float]] = {}


def _allow(ip: str) -> bool:
    now = time.monotonic()
    tokens, last = _buckets.get(ip, (RATE_LIMIT, now))
    tokens = min(RATE_LIMIT, tokens + (now - last) * RATE_LIMIT / 60)
    if tokens < 1:
        _buckets[ip] = [tokens, now]
        return False
    _buckets[ip] = [tokens - 1, now]
    if len(_buckets) > 10_000:
        for k in [k for k, (t, l) in _buckets.items() if now - l > 120][:5000]:
            _buckets.pop(k, None)
    return True


# ------ [REQUEST SIZE] ------
# JSON bodies are read into memory before the session is checked, so large ones are refused here. The two upload
# routes are streamed to disk instead, and need to know the length in advance to check quota and free space.
_STREAMED = re.compile(r"POST /api/upload|PUT /api/uploads/[^/]+")


def _refusal(request: Request) -> JSONResponse | None:
    if request.method in ("GET", "HEAD", "OPTIONS") or not request.url.path.startswith("/api/"):
        return None
    length = request.headers.get("content-length", "")
    if "transfer-encoding" in request.headers or (length and not (length.isascii() and length.isdigit())):
        return JSONResponse({"detail": "The request must declare its length"}, 411)
    if _STREAMED.fullmatch(f"{request.method} {request.url.path}"):
        return None if length else JSONResponse({"detail": "The request must declare its length"}, 411)
    if int(length or 0) > MAX_BODY:
        return JSONResponse({"detail": "Request too large"}, 413)
    return None


# ------ [SECURITY HEADERS] ------
# Added to every response, errors included. API answers are never stored by the browser.
@app.middleware("http")
async def rate_limit(request: Request, call_next):
    if RATE_LIMIT and request.url.path.startswith("/api/") and not _allow(auth.client_ip(request)):
        return JSONResponse({"detail": "Too many requests. Wait a moment"}, status_code=429,
                            headers={"Retry-After": "10"})
    return _refusal(request) or await call_next(request)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("Content-Security-Policy", CSP)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    elif request.url.path in ("/", "/index.html"):
        response.headers["Cache-Control"] = "no-cache"
    return response


# ------ [ROUTES AND STATIC FILES] ------
# The API goes first; anything else is the compiled frontend, or a hint when it has not been built yet.
app.include_router(routes.router)


if FRONTEND_DIR.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
else:
    @app.get("/", response_class=PlainTextResponse)
    def missing_frontend():
        return "The frontend is not built yet:  cd frontend && npm install && npm run build"
