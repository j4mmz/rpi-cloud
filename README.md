# MyCloud Pi

A small personal file cloud for a Raspberry Pi. Sign in, browse folders, upload, download, preview, rename, move
and delete files, with a trash bin. The interface draws your storage as an isometric city: every file is a tower,
and the bigger the file, the taller the tower.

![MyCloud Pi](docs/screenshot.png)

- **One container**, no external database: FastAPI and SQLite.
- **Large files**: uploads and downloads are streamed, folders download as a ZIP generated on the fly, and the API
  has resumable uploads.
- **Live**: every open tab sees the changes at once, through a WebSocket.
- **Safe by default**: listens only on localhost, has no default password, sessions that can be revoked, and a lock
  after repeated failures. See [SECURITY.md](SECURITY.md).
- **No third parties**: no CDN, no telemetry. Even the font is local.

It has a single storage shared by all its users: it is meant for one person or one household, not for hosting
strangers.

## Requirements

A 64-bit Raspberry Pi (tested on a Raspberry Pi 5 with Debian 13) or any amd64/arm64 Linux machine with Docker and
Docker Compose 2.24 or newer.

## Quick start

```bash
git clone https://github.com/j4mmz/rpi-cloud.git mycloud && cd mycloud
mkdir -p storage data              # they must exist first, or Docker creates them as root
cp .env.example .env               # optional settings
docker compose up -d --build
docker compose exec mycloud cat data/initial-password.txt     # password of the user "admin"
docker compose exec mycloud python manage.py passwd admin     # choose your own
```

Open <http://127.0.0.1:8001>. To use it from other devices you need HTTPS: Tailscale, the included Caddy
configuration or your own reverse proxy. All three are explained in [docs/INSTALL.md](docs/INSTALL.md).

## Management

```bash
docker compose exec mycloud python manage.py passwd [user]    # change a password, or create the user
docker compose exec mycloud python manage.py users            # list users
docker compose exec mycloud python manage.py sessions         # list open sessions
docker compose exec mycloud python manage.py logout-all       # close every session
docker compose exec mycloud python manage.py unlock           # clear the locks caused by failed logins
docker compose exec mycloud python manage.py backup           # save a copy of data/ as a ZIP file
```

## Development

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m uvicorn main:app --port 8001 --reload     # API
cd frontend && npm install && npm run dev                     # interface on http://localhost:5173
```

```bash
.venv/bin/python -m pytest -q           # API tests, always on temporary folders
cd frontend && npm run check            # Svelte checks
```

The first start creates `storage/` and `data/` inside the project. Set `MYCLOUD_STORAGE` and `MYCLOUD_DATA` to work
somewhere else.

## Project layout

```
main.py               FastAPI application: start-up, limits, headers and static files
manage.py             command line management
backend/              API, authentication, file operations, maintenance
frontend/             Svelte 5 interface, compiled to frontend/dist
tests/                pytest suite
caddy/                HTTPS configuration for compose.https.yaml
deploy/               systemd service, to run it without Docker
docs/                 installation, architecture and API
```

| Document | Contents |
|---|---|
| [docs/INSTALL.md](docs/INSTALL.md) | Installation, HTTPS, settings, updates and backups |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | How it works inside and why |
| [docs/API.md](docs/API.md) | HTTP and WebSocket reference |
| [SECURITY.md](SECURITY.md) | Protections, limits and how to report a problem |

## License

[MIT](LICENSE)
