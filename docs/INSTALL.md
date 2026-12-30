# Installation

## 1. Prepare the machine

Install Docker with the [official script](https://docs.docker.com/engine/install/debian/) and check it:

```bash
docker compose version      # 2.24 or newer
```

Download the project and create the two folders. If they do not exist, Docker creates them as root and the
application cannot write in them.

```bash
git clone https://github.com/j4mmz/rpi-cloud.git mycloud && cd mycloud
mkdir -p storage data
cp .env.example .env
```

| Folder | Contents |
|---|---|
| `storage/` | your files, plus an internal `.mycloud/` folder with trash, unfinished uploads and thumbnails |
| `data/` | users, signing key, database and automatic backups |

To keep the files on another disk, set `MYCLOUD_STORAGE_PATH=/mnt/disk/mycloud` in `.env`. That folder has to belong
to the user given by `MYCLOUD_UID` and `MYCLOUD_GID` (1000 by default; check yours with `id`).

## 2. Start

```bash
docker compose up -d --build
docker compose exec mycloud cat data/initial-password.txt     # generated for the user "admin"
docker compose exec mycloud python manage.py passwd admin     # choose your own
```

On a server, set `MYCLOUD_RESTART=unless-stopped` in `.env` so that it comes back after a reboot.

## 3. Reach it from other devices

The port is published on `127.0.0.1` only. Choose one way to get in:

### Tailscale (recommended)

Your devices reach the Raspberry through a private network and nothing is opened on the router.

```bash
sudo tailscale serve --bg --https=8443 http://127.0.0.1:8001
```

The address is `https://<machine>.<tailnet>.ts.net:8443`. Tailscale adds the HTTPS certificate and forwards the
real address of each visitor. For the application to trust it, put the gateway of its Docker network in `.env`:

```bash
docker network inspect mycloud_default --format '{{range .IPAM.Config}}{{.Gateway}}{{end}}'
# .env:  MYCLOUD_TRUSTED_PROXIES=<the address above>
docker compose up -d
```

### Caddy

```bash
# .env:  MYCLOUD_DOMAIN=cloud.example.com
docker compose -f compose.yaml -f compose.https.yaml up -d --build
```

A public domain gets a Let's Encrypt certificate, which needs ports 80 and 443 open to the internet. A local name such
as `mycloud.local`, or an IP address, gets a certificate from Caddy's internal authority; each device will show a
warning until you install `caddy/data/caddy/pki/authorities/local/root.crt`.

### Your own proxy

Forward to `127.0.0.1:8001`, including WebSockets, without a limit on the request size. Set
`MYCLOUD_TRUSTED_PROXIES` to the address the proxy connects from, as seen by the container.

## Settings

An empty variable means "use the default".

| Variable | Default | Meaning |
|---|---|---|
| `MYCLOUD_USER` | `admin` | user created on the first start |
| `MYCLOUD_INITIAL_PASSWORD` | random | its password; if it is too weak, the server refuses to start |
| `MYCLOUD_PORT` / `MYCLOUD_BIND` | `8001` / `127.0.0.1` | published port and address |
| `MYCLOUD_STORAGE_PATH` / `MYCLOUD_DATA_PATH` | `./storage` / `./data` | folders on the host |
| `MYCLOUD_UID` / `MYCLOUD_GID` | `1000` | owner of the files; rebuild after changing it |
| `MYCLOUD_RESTART` | `no` | Docker restart policy |
| `MYCLOUD_MEMORY` | `1g` | maximum memory of the container |
| `MYCLOUD_SESSION_HOURS` | `8` | length of a session |
| `MYCLOUD_MAX_UPLOAD_GB` / `MYCLOUD_QUOTA_GB` | `0` / `0` | largest file and total quota; 0 is unlimited |
| `MYCLOUD_TRASH_DAYS` | `30` | days in the trash; 0 is forever |
| `MYCLOUD_RATE_LIMIT` | `1200` | API requests per minute and address; 0 is unlimited |
| `MYCLOUD_BACKUP_HOURS` / `_KEEP` / `_DIR` | `24` / `7` / `data/backups` | automatic backups of `data/` |
| `MYCLOUD_TRUSTED_PROXIES` | none | addresses or networks whose `X-Forwarded-*` headers are trusted |
| `MYCLOUD_SECURE_COOKIE` | `auto` | `auto` (when the visit arrives over HTTPS), `1` or `0` |
| `MYCLOUD_DOMAIN`, `MYCLOUD_HTTPS_PORT`, `MYCLOUD_HTTP_PORT` | `mycloud.local`, `443`, `80` | only for Caddy |

Without Docker there are three more: `MYCLOUD_STORAGE`, `MYCLOUD_DATA` and `MYCLOUD_FRONTEND` are the folders as the
application sees them, and `MYCLOUD_SIZE_RESCAN_MIN` (30) is how often folder sizes are recalculated.

## Update

```bash
git pull
docker compose up -d --build
```

## Backups

`data/` is copied every 24 hours to `data/backups/`, and the last seven copies are kept. **Your files are not
included**: copy `storage/` to another disk yourself, for example with `rsync`.

Open sessions are not copied. To restore: `docker compose down`, unzip the copy inside `data/`, and `docker compose up -d`. The copies contain the
password hashes and the signing key, so treat them as secrets.

## Without Docker

```bash
sudo useradd --system --home /opt/mycloud mycloud
sudo git clone https://github.com/j4mmz/rpi-cloud.git /opt/mycloud && cd /opt/mycloud
sudo python3 -m venv .venv && sudo .venv/bin/pip install -r requirements.txt
cd frontend && sudo npm ci && sudo npm run build && cd ..
sudo install -d -o mycloud -g mycloud -m 700 storage data
sudo cp deploy/mycloud.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now mycloud
sudo cat data/initial-password.txt
```

## Problems

| Symptom | Cause |
|---|---|
| `Permission denied` in the logs | `storage/` or `data/` belong to root: `sudo chown -R 1000:1000 storage data` |
| "Too many attempts" | wait, or `docker compose exec mycloud python manage.py unlock` |
| Forgotten password | `docker compose exec mycloud python manage.py passwd <user>` |
| The page loads but nothing is live | the proxy does not forward WebSockets, or its address is not in `MYCLOUD_TRUSTED_PROXIES` |
