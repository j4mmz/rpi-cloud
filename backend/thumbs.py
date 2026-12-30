# ------ [THUMBNAILS] ------
# Small WebP versions of the images, cached on disk. Pillow is optional: without it there are no thumbnails.
import hashlib
import os
import threading
import time
import uuid
from pathlib import Path

from fastapi import HTTPException

from .config import THUMBS_DIR, TMP_DIR

# ------ [LIMITS] ------
# Only two sizes, one image decoded at a time, and caps on file size and pixels against decompression bombs.
# Large JPEG photos still work, because they are decoded at a reduced size.
SIZES = (256, 1280)
MAX_SOURCE = 200 * 1024 * 1024
THUMB_EXT = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".avif", ".tif", ".tiff"}

MAX_PIXELS = 40_000_000
FORMATS = ("JPEG", "PNG", "GIF", "WEBP", "BMP", "AVIF", "TIFF")

_slot = threading.Lock()

try:
    from PIL import Image, ImageOps

    Image.MAX_IMAGE_PIXELS = 120_000_000
    AVAILABLE = True
except ImportError:
    AVAILABLE = False


# ------ [GENERATION] ------
# The cache key includes modification time and size, so an edited image gets a new thumbnail.
def supported(p: Path) -> bool:
    return AVAILABLE and p.suffix.lower() in THUMB_EXT


def _cache_path(p: Path, size: int) -> Path:
    st = p.stat()
    key = hashlib.sha256(f"{p}\0{st.st_mtime_ns}\0{st.st_size}\0{size}".encode()).hexdigest()[:40]
    return THUMBS_DIR / key[:2] / f"{key}.webp"


def thumbnail(p: Path, size: int) -> Path:
    if size not in SIZES:
        raise HTTPException(400, f"Invalid size (use {' or '.join(map(str, SIZES))})")
    if not supported(p):
        raise HTTPException(415, "No thumbnail for this type")
    if p.stat().st_size > MAX_SOURCE:
        raise HTTPException(413, "Image too large to generate a thumbnail")
    out = _cache_path(p, size)
    if out.exists():
        return out
    with _slot:
        if out.exists():
            return out
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = TMP_DIR / f"{uuid.uuid4().hex}.thumb.webp"
        try:
            with Image.open(p, formats=FORMATS) as im:
                im.draft("RGB", (size, size))
                if im.width * im.height > MAX_PIXELS:
                    raise HTTPException(415, "Image too large to generate a thumbnail")
                im = ImageOps.exif_transpose(im)
                im.thumbnail((size, size), Image.Resampling.LANCZOS)
                if im.mode not in ("RGB", "RGBA"):
                    im = im.convert("RGBA" if "A" in im.getbands() or "transparency" in im.info else "RGB")
                im.save(tmp, "WEBP", quality=80, method=4)
            os.replace(tmp, out)
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(415, "The thumbnail could not be generated") from e
        finally:
            tmp.unlink(missing_ok=True)
    return out


# ------ [CACHE CLEAN-UP] ------
# Thumbnails nobody has requested for a month are deleted; viewing one refreshes its date.
def purge(max_age_days: float = 30) -> int:
    limit = time.time() - max_age_days * 86400
    n = 0
    for f in THUMBS_DIR.glob("*/*.webp"):
        try:
            if f.stat().st_atime < limit and f.stat().st_mtime < limit:
                f.unlink()
                n += 1
        except OSError:
            pass
    return n


def touch(path: Path):
    try:
        if time.time() - path.stat().st_mtime > 86400:
            os.utime(path)
    except OSError:
        pass
