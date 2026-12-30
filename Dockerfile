# ------ [STAGE 1: FRONTEND] ------
# Compiles the Svelte interface. Dependencies go first so they stay cached while package-lock.json does not change.
FROM node:22-slim AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ------ [STAGE 2: RUNTIME] ------
# Final image: Python and the compiled interface, without Node.
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# ------ [UNPRIVILEGED USER] ------
# The app does not run as root. UID and GID should match the owner of the host folders (see `id`).
ARG UID=1000
ARG GID=1000
RUN groupadd --gid ${GID} app && useradd --uid ${UID} --gid ${GID} --no-create-home --shell /usr/sbin/nologin app
WORKDIR /app

# ------ [DEPENDENCIES] ------
# Every version is pinned. If there is no prebuilt Pillow (32-bit ARM), a compiler is installed and it is built here.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
 || (apt-get update \
     && apt-get install -y --no-install-recommends gcc libc6-dev libjpeg-dev zlib1g-dev libwebp-dev \
     && pip install --no-cache-dir -r requirements.txt \
     && rm -rf /var/lib/apt/lists/*)

# ------ [APPLICATION] ------
# Code, compiled interface and the two folders where compose.yaml mounts the data.
COPY main.py manage.py ./
COPY backend/ ./backend/
COPY --from=frontend /build/dist ./frontend/dist
RUN mkdir -p /app/storage /app/data && chown app:app /app/storage /app/data

# ------ [EXECUTION] ------
# Listens on every interface of the container; compose.yaml decides who can reach it from outside. The application
# itself decides which proxy headers to trust, and keeps its own activity log.
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/', timeout=3)"
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--no-server-header", "--no-proxy-headers", "--no-access-log"]
