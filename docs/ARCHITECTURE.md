# Architecture

```
browser ── HTTPS ──> proxy (Tailscale, Caddy) ── HTTP ──> uvicorn + FastAPI
                                                             ├── storage/   files, trash, thumbnails
                                                             ├── data/      users.json, secret.key, mycloud.db
                                                             └── frontend/dist   compiled interface
```

A single Python process serves the API, the WebSocket and the compiled interface. There is no separate database or
queue: SQLite and a few background threads are enough for a personal cloud, and they fit comfortably in a Raspberry Pi.

## Backend

| Module | Responsibility |
|---|---|
| `main.py` | start-up and shutdown, rate limit, security headers, static files |
| `backend/config.py` | environment variables, folders and constants |
| `backend/auth.py` | password hashing, signed tokens, sessions, cookie, client address, brute-force lock |
| `backend/routes.py` | endpoints; each one validates, calls another module and records the action |
| `backend/storage.py` | every file operation: safe paths, uploads, move, trash, ZIP, quota |
| `backend/sizes.py` | folder sizes, calculated in a background thread and cached |
| `backend/thumbs.py` | WebP thumbnails with Pillow |
| `backend/activity.py` | activity log |
| `backend/hub.py` | sends log entries and folder sizes to every open WebSocket |
| `backend/maintenance.py` | every 10 minutes: expired trash, sessions and uploads, old thumbnails, backups |
| `backend/backup.py` | ZIP copies of `data/` |
| `backend/db.py` | SQLite connection and schema |

Endpoints that touch the disk are plain functions, which FastAPI runs in a thread pool. Only uploads and the WebSocket
are asynchronous.

### Paths

Every path sent by the client goes through `storage.resolve`. It normalizes it, follows symbolic links and checks that
the result is still inside the storage and outside the reserved `.mycloud/` folder. New names go through
`storage.check_name`.

### Uploads

The body of the request *is* the file. It is written in blocks to a temporary file inside the storage and then placed
under its final name. There is no multipart parsing and no second copy on disk.

`storage.place` puts a file in its destination without ever overwriting another one, even with several uploads at the
same time. Files use a hard link, which fails if the name exists. On disks without hard links, such as exFAT, the name is
reserved first with an exclusive creation. If the name is taken, the file becomes `name (1).ext`.

Resumable uploads keep their state in `.mycloud/uploads/`. Each chunk is a separate request with its offset; if the
connection fails, the client asks how much arrived and continues from there.

### Trash

Deleting moves the item to `.mycloud/trash/<id>/`, on the same disk, so it is an instant rename whatever its size. The
original location is stored in SQLite.

### ZIP downloads

The archive is written directly to the network, without a temporary file. It is not compressed: photos, video and music
already are, and compressing them again would only keep the processor busy.

### Folder sizes

Listing a folder must not wait for a full walk of the disk. `sizes.py` calculates sizes in a thread, caches them and
announces each result through the WebSocket. Every change drops the size of the path, its parents and its children. A
generation counter discards the results that were being calculated when something changed.

### Sessions

Signing in creates a row in `sessions` and a signed HS256 token that carries its id. The token also carries a mark of
the current password. It is only valid while the row exists, has not expired and the password is the same, so signing
out, closing a session remotely or changing the password take effect at once.

## Frontend

Svelte 5 with runes. The stores (`*.svelte.js`) hold the state and talk to the API; the components only draw it.

| File | Responsibility |
|---|---|
| `App.svelte` | switches between loading, sign-in and explorer |
| `lib/Explorer.svelte` | file list, search, selection, toolbar and context menu |
| `lib/Scene.svelte` | the city: a 2D canvas in isometric projection, without libraries |
| `lib/Preview.svelte` | details and preview of the selected file |
| `lib/live.svelte.js` | WebSocket with automatic reconnection |
| `lib/files.svelte.js` | current folder, selection and operations |
| `lib/uploads.svelte.js` | upload queue, two at a time |
| `lib/api.js` | `fetch` with the custom header, readable errors and handling of expired sessions |

The city duplicates the list, so it is hidden from screen readers. Everything can be done from the list with the
keyboard. The canvas is only redrawn when something changes.

Downloads are ordinary links: the browser sends the session cookie by itself, so files never go through memory.

## Decisions

| Decision | Reason |
|---|---|
| Session in an `HttpOnly` cookie | JavaScript cannot read it, and downloads, images and video work with plain links |
| One image decoded at a time, 40 megapixels at most | memory of the Raspberry Pi |
| 200 MB of free disk are always kept | a full disk would break the database |
| Local font and no inlined assets | the content security policy only allows files from the same origin |
| Never served inline: HTML and SVG | they can contain scripts |

## Known limits

- One shared storage: users have separate passwords and sessions, but all of them see the same files.
- Search only looks in the current folder.
- The ZIP has no known length in advance, so the browser cannot show a percentage.
- The interface does not use resumable uploads yet; they are only available in the API.
