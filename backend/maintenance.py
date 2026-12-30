# ------ [MAINTENANCE] ------
# Background loop: expired sessions and trash, abandoned uploads, old thumbnails, backups and folder size
# refresh.
import asyncio
import time

from fastapi.concurrency import run_in_threadpool

from . import activity, auth, backup, sizes, storage, thumbs
from .config import SIZE_RESCAN_MINUTES

INTERVAL = 600
_last_rescan = 0.0


# ------ [SINGLE PASS] ------
# Everything that has to be checked, in order. It is synchronous and runs in a worker thread.
def run_once():
    global _last_rescan
    auth.purge_expired()
    expired = storage.purge_trash()
    if expired:
        activity.add("DELETE", f"TRASH · {len(expired)} expired item(s) deleted", "system", "-")
    storage.purge_uploads()
    thumbs.purge()
    if backup.due():
        out = backup.create()
        activity.add("BACKUP", f"DATA BACKUP · {out.name}", "system", "-")
    if SIZE_RESCAN_MINUTES and time.time() - _last_rescan > SIZE_RESCAN_MINUTES * 60:
        _last_rescan = time.time()
        sizes.refresh()


# ------ [LOOP] ------
# Repeats the pass every ten minutes. An error is printed and never stops the loop.
async def run():
    await asyncio.sleep(5)
    while True:
        try:
            await run_in_threadpool(run_once)
        except Exception as e:
            print(f"// maintenance: {e!r}", flush=True)
        await asyncio.sleep(INTERVAL)
