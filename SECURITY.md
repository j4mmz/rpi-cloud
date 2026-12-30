# Security

MyCloud Pi is meant for one person or one household, behind Tailscale or a proxy with HTTPS.

## Protections

| Threat | Protection |
|---|---|
| Password guessing | 5 failures in 5 minutes lock the address, and 20 in 15 minutes lock the user. Checks go one at a time and the count survives a restart |
| Stolen database | passwords are salted scrypt hashes |
| Stolen session | `HttpOnly`, `SameSite=Strict` cookie, `Secure` over HTTPS, 8 hours long and revocable at once |
| Another website acting for you (CSRF) | a custom header is required on every request that changes something |
| Script injection (XSS) | names are always written as text, strict content security policy, and HTML and SVG are never served inline |
| Leaving the storage folder | every path is normalized, its links are resolved, and the result is checked |
| Filling the memory or the disk | limits on request size, requests per minute, image pixels, uploads, logs and container memory |
| Invented addresses | `X-Forwarded-*` headers are only trusted when they come from `MYCLOUD_TRUSTED_PROXIES` |
| A bug in the application | the container runs without root or capabilities, on a read-only image |

There is no default password. If you do not set one, a random one is saved in `data/initial-password.txt`, readable only
by its owner, and the file is deleted when you change it.

## What you should know

- **All users see the same files.** They only have separate passwords and sessions.
- **Files are not encrypted on disk.** Whoever has the disk can read them.
- **Backups of `data/` are secrets.** They contain the password hashes and the signing key.
- **Cookies do not distinguish ports.** If you publish several applications on the same host name, for example
  `pi.example.ts.net:8443` and `pi.example.ts.net:9000`, the browser sends the cookies of each one to all of them. Publish
  only applications you trust on that name, and give the others their own name, for example with Tailscale Services.
- **Someone can lock you out on purpose** by failing your password 20 times. `python manage.py unlock` clears it.
- Do not publish the port with `MYCLOUD_BIND=0.0.0.0` without HTTPS in front: the password would travel unencrypted.

## Reporting a problem

Please do not open a public issue. Use *Report a vulnerability* in the Security tab of the repository.
