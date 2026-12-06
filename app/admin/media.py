"""Image uploads: validated, re-encoded to WebP (strips metadata and any embedded payload),
resized to 1600 px and 800 px, and stored with random names on disk, in Vercel Blob,
or in Cloudflare R2."""

from __future__ import annotations

import io
import logging
import uuid
from pathlib import Path
from typing import Any, Protocol
from urllib.request import Request, urlopen

from starlette.datastructures import UploadFile  # what request.form() returns
from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import LeaderRecord, MediaFile, NewsRecord

log = logging.getLogger("igo.media")

ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
MAX_PIXELS = 40_000_000
MIN_WIDTH = 600
SIZES = {"large": 1600, "small": 800}
ONE_YEAR = 365 * 24 * 60 * 60


class ImageUploadError(ValueError):
    pass


def media_dir() -> Path:
    path = Path(get_settings().media_dir)
    path.mkdir(parents=True, exist_ok=True)
    return path


# --------------------------------------------------------------------------- storage
class MediaStorage(Protocol):
    def save(self, name: str, data: bytes) -> str | None:
        """Store a WebP file. Returns its public URL, or None when served from /media."""

    def delete(self, media: MediaFile) -> None: ...


class LocalMediaStorage:
    """Files in MEDIA_DIR, served by the app (or Nginx) at /media/<name>."""

    def save(self, name: str, data: bytes) -> str | None:
        (media_dir() / name).write_bytes(data)
        return None

    def delete(self, media: MediaFile) -> None:
        folder = media_dir()
        for name in (media.file_name, media.small_name):
            (folder / name).unlink(missing_ok=True)


class BlobMediaStorage:
    """Public Vercel Blob store. On Vercel the SDK authenticates automatically once the store
    is connected to the project; elsewhere set BLOB_READ_WRITE_TOKEN."""

    def __init__(self, client: Any = None) -> None:
        self._client = client

    @property
    def client(self) -> Any:
        if self._client is None:
            from vercel.blob import sync  # imported lazily: only needed with MEDIA_STORAGE=blob
            self._client = sync
        return self._client

    def save(self, name: str, data: bytes) -> str | None:
        result = self.client.put_blob(f"media/{name}", data, access="public", content_type="image/webp",
                                      cache_control_max_age=ONE_YEAR)
        return result.url

    def delete(self, media: MediaFile) -> None:
        urls = [u for u in (media.url, media.small_url) if u]
        if urls:
            self.client.delete_blob(urls)


class R2MediaStorage:
    """The Cloudflare Container's private HTTP route into the Worker's R2 binding."""

    def save(self, name: str, data: bytes) -> None:
        request = Request(f"http://igo-media.internal/media/{name}", data=data, method="PUT",
                          headers={"Content-Type": "image/webp"})
        with urlopen(request, timeout=10):
            pass  # The public image is served from /media on the website's own origin.

    def delete(self, media: MediaFile) -> None:
        request = Request(f"http://igo-media.internal/media/{media.file_name}", method="DELETE")
        with urlopen(request, timeout=10):
            pass  # The Worker deletes both sizes in one R2 call.


_storage: MediaStorage | None = None


def media_storage() -> MediaStorage:
    global _storage
    if _storage is None:
        stores = {"local": LocalMediaStorage, "blob": BlobMediaStorage, "r2": R2MediaStorage}
        _storage = stores[get_settings().media_storage]()
    return _storage


def _webp(im: Image.Image, quality: int) -> bytes:
    buf = io.BytesIO()
    im.save(buf, "WEBP", quality=quality, method=5)
    return buf.getvalue()


def _megabytes(n: int) -> str:
    return f"{n / (1024 * 1024):.1f}".removesuffix(".0")


def has_upload(upload) -> bool:
    return isinstance(upload, UploadFile) and bool(upload.filename) and (upload.size or 0) > 0


def _resized(im: Image.Image, width: int) -> Image.Image:
    if im.width <= width:
        return im.copy()
    height = round(im.height * width / im.width)
    return im.resize((width, height), Image.Resampling.LANCZOS)


def save_image(db: Session, upload: UploadFile, user_id: int | None) -> MediaFile:
    limit = get_settings().upload_max_bytes
    data = upload.file.read(limit + 1)
    if not data:
        raise ImageUploadError("The selected file is empty.")
    if len(data) > limit:
        raise ImageUploadError(f"The image is larger than {_megabytes(limit)} MB. Please use a smaller file.")
    try:
        with Image.open(io.BytesIO(data)) as probe:
            fmt = probe.format
            if probe.width * probe.height > MAX_PIXELS:
                raise ImageUploadError("The image dimensions are too large.")
            probe.verify()
    except ImageUploadError:
        raise
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ImageUploadError("This file isn't a supported image. Please use JPG, PNG or WebP.") from exc
    if fmt not in ALLOWED_FORMATS:
        raise ImageUploadError("Please use a JPG, PNG or WebP image.")

    with Image.open(io.BytesIO(data)) as raw:
        im = ImageOps.exif_transpose(raw)
        im = im.convert("RGBA" if "A" in im.getbands() else "RGB")
    if im.width < MIN_WIDTH:
        raise ImageUploadError(f"The image is too small. Use one at least {MIN_WIDTH} pixels wide.")

    stem = uuid.uuid4().hex
    large = _resized(im, SIZES["large"])
    small = _resized(im, SIZES["small"])
    large_name, small_name = f"{stem}.webp", f"{stem}-800.webp"
    large_bytes, small_bytes = _webp(large, 82), _webp(small, 80)
    storage = media_storage()
    record = MediaFile(file_name=large_name, small_name=small_name, width=large.width, height=large.height,
                       size_bytes=len(large_bytes), original_name=(upload.filename or "")[:255],
                       created_by=user_id)
    try:
        record.url = storage.save(large_name, large_bytes)
        record.small_url = storage.save(small_name, small_bytes)
    except Exception as exc:  # noqa: BLE001 - storage service/network errors of any kind
        log.exception("could not store uploaded image")
        try:
            storage.delete(record)
        except Exception:  # noqa: BLE001 - preserve the original upload failure
            log.exception("could not clean up failed image upload")
        raise ImageUploadError("The image could not be stored just now. Please try again in a moment.") from exc
    db.add(record)
    db.flush()
    return record


def delete_if_unused(db: Session, media: MediaFile | None) -> None:
    if media is None:
        return
    for model, column in ((NewsRecord, NewsRecord.cover_image_id), (LeaderRecord, LeaderRecord.photo_id)):
        if db.scalar(select(func.count()).select_from(model).where(column == media.id)):
            return
    try:
        media_storage().delete(media)
    except Exception:  # noqa: BLE001 - an orphaned file must not block the editor
        log.exception("could not delete stored image %s", media.file_name)
    db.delete(media)
