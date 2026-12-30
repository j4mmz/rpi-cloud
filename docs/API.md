# API

Everything is under `/api`. The session travels in the cookie `mycloud_session`, set by `POST /login`.

- Every request that is not a `GET` needs the header `X-Requested-With: mycloud`. Otherwise the answer is 403.
- Every endpoint needs a session, except `/login` and `/logout`. Otherwise the answer is 401.
- Errors are `{"detail": "text for the user"}`.
- Paths are relative to the storage and use `/`. The empty path is the root. Dates are milliseconds since the epoch.

## Session

| Request | Body | Answer |
|---|---|---|
| `POST /login` | `{username, password}` | `{user, ip}`, 401 wrong credentials, 429 locked |
| `POST /logout` | | revokes the session |
| `GET /me` | | `{user, ip}` |
| `POST /password` | `{current, new}` | changes the password and closes the other sessions; 403, 400 |
| `GET /sessions` | | open sessions of the user; `current` marks this one |
| `DELETE /sessions/{id}` | | closes one session |
| `DELETE /sessions` | | closes all the others |

## Files

| Request | Parameters or body | Answer |
|---|---|---|
| `GET /files` | `path` | content of the folder: `name, is_dir, size, mtime, count, tree_size` |
| `POST /folders` | `{path, name}` | creates a folder |
| `POST /rename` | `{path, new_name}` | renames |
| `POST /move` | `{paths, dest}` | moves everything or nothing |
| `GET /usage` | | `files, trash, quota, max_upload, disk_free` in bytes |
| `GET /log` | `limit` | latest activity |

`tree_size` is the size of a folder with everything inside. It is `null` until it has been calculated; then it arrives
through the WebSocket.

## Upload

| Request | Parameters or body | Answer |
|---|---|---|
| `POST /upload` | `path`, `name`, and the raw file as body | `{path, name, size}` |
| `POST /uploads` | `{path, name, size}` | starts a resumable upload: `{id, offset, size, chunk}` |
| `PUT /uploads/{id}` | `offset`, and the raw chunk as body | `{offset, size, done}`, plus `path` and `name` when done; 409 if the offset is not the real one |
| `GET /uploads/{id}` | | `{id, offset, size, name, dir, chunk}`: `offset` is how much has arrived |
| `DELETE /uploads/{id}` | | cancels it |

Both upload requests must declare their length (411). 413 means that the file is over the maximum size, and 507 that the
disk or the quota are full, counting the uploads still in progress. An existing file is never
overwritten: the new one gets a number.

```bash
curl -b jar.txt -H 'X-Requested-With: mycloud' --data-binary @photo.jpg \
     'http://127.0.0.1:8001/api/upload?path=photos&name=photo.jpg'
```

## Download and preview

| Request | Parameters | Answer |
|---|---|---|
| `GET /download` | `path` | the file, with support for ranges |
| `GET /archive` | `dir`, `names` (repeated) | ZIP with the chosen items |
| `GET /raw` | `path` | the file inline: only images, video, audio and PDF |
| `GET /thumb` | `path`, `size` (256 or 1280), `v` | WebP thumbnail; with `v` the browser keeps it for a day |
| `GET /text` | `path` | first 64 KB of a text file |

## Trash

| Request | Body | Answer |
|---|---|---|
| `POST /trash` | `{paths}` | moves to the trash |
| `GET /trash` | | content, with `expires_at` |
| `POST /trash/{id}/restore` | | puts it back in its original folder |
| `DELETE /trash/{id}` | | deletes one item forever |
| `DELETE /trash` | | empties the trash |

## WebSocket

`GET /ws` needs the session cookie and an `Origin` that matches the host. Otherwise it is closed with code 4401.

| Message | When |
|---|---|
| `{type: "hello"}` | when it opens |
| `{type: "log", entry}` | on every recorded action |
| `{type: "dirsize", path, size}` | when the size of a folder has been calculated |
| `{type: "ping"}` | after 10 seconds without messages |
