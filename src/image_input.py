"""Fetch the start image (URL or zip). Zip-slip and decompression-bomb safe."""

from __future__ import annotations

import logging
import os
import zipfile
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

import numpy as np
import requests
from PIL import Image, UnidentifiedImageError

from .secret_utils import redact

log = logging.getLogger(__name__)

MAX_DOWNLOAD_BYTES = 256 * 2**20  # 256 MiB
MAX_UNPACKED_BYTES = 256 * 2**20
MAX_IMAGE_BYTES = 40 * 2**20
MAX_IMAGE_PIXELS = 40_000_000
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff")
CONTENT_TYPE_EXT = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "image/bmp": ".bmp",
    "image/tiff": ".tiff",
}


class ImageInputError(ValueError):
    pass


@dataclass
class ImageReport:
    source: str
    path: str = ""
    width: int = 0
    height: int = 0
    skipped_zip_slip: int = 0
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "path": self.path,
            "width": self.width,
            "height": self.height,
            "skipped_zip_slip": self.skipped_zip_slip,
        }


def _download(url: str, dest: str, limit: int = MAX_DOWNLOAD_BYTES) -> tuple[str, str]:
    log.info("downloading start image")
    with requests.get(url, stream=True, timeout=(15, 300), allow_redirects=True) as r:
        if r.status_code != 200:
            raise ImageInputError(f"download returned HTTP {r.status_code}")
        size = 0
        with open(dest, "wb") as f:
            for chunk in r.iter_content(chunk_size=1 << 20):
                if not chunk:
                    continue
                size += len(chunk)
                if size > limit:
                    raise ImageInputError(f"download is larger than {limit} bytes")
                f.write(chunk)
        return dest, r.headers.get("Content-Type", "")


def _safe_member(base: str, name: str) -> str | None:
    # Zip-slip: refuse members that would escape dest (including names with .. or abs paths).
    cleaned = name.replace("\\", "/")
    if cleaned.startswith("/") or cleaned.startswith("\\") or (len(cleaned) > 1 and cleaned[1] == ":"):
        return None
    target = os.path.realpath(os.path.join(base, cleaned))
    root = os.path.realpath(base)
    if not target.startswith(root + os.sep) and target != root:
        return None
    return target


def _extract(archive: str, dest: str) -> int:
    """Extract a zip into dest. Returns the number of members skipped as zip-slip."""
    os.makedirs(dest, exist_ok=True)
    total = 0
    slipped = 0
    if not zipfile.is_zipfile(archive):
        raise ImageInputError("archive is not a zip file")
    with zipfile.ZipFile(archive) as z:
        for m in z.infolist():
            if m.is_dir():
                continue
            total += max(m.file_size, 0)
            if total > MAX_UNPACKED_BYTES:
                raise ImageInputError("zip unpacks to more than the allowed size")
            target = _safe_member(dest, m.filename)
            if target is None:
                slipped += 1
                log.warning("zip-slip member skipped: %s", m.filename)
                continue
            os.makedirs(os.path.dirname(target) or dest, exist_ok=True)
            written = 0
            with z.open(m) as src, open(target, "wb") as out:
                while True:
                    chunk = src.read(1 << 20)
                    if not chunk:
                        break
                    written += len(chunk)
                    if written > MAX_IMAGE_BYTES:
                        raise ImageInputError(f"zip member exceeds {MAX_IMAGE_BYTES} bytes")
                    out.write(chunk)
    return slipped


def _looks_like_zip(path: str, content_type: str, url: str) -> bool:
    if zipfile.is_zipfile(path):
        return True
    ct = (content_type or "").split(";")[0].strip().lower()
    if ct in {"application/zip", "application/x-zip-compressed"}:
        return True
    parsed = urlparse(url)
    return parsed.path.lower().endswith(".zip")


def validate_image(path: str) -> tuple[bool, str | None]:
    if not os.path.isfile(path):
        return False, "file not found"
    if os.path.getsize(path) > MAX_IMAGE_BYTES:
        return False, f"exceeds byte limit of {MAX_IMAGE_BYTES}"
    try:
        with Image.open(path) as im:
            im.verify()
        with Image.open(path) as im:
            w, h = im.size
            if w * h > MAX_IMAGE_PIXELS:
                return False, f"image exceeds pixel limit ({w}x{h})"
    except UnidentifiedImageError:
        return False, "not a recognisable image"
    except Exception as exc:
        return False, redact(str(exc)).splitlines()[0][:200]
    return True, None


def load_rgb_numpy(path: str) -> np.ndarray:
    with Image.open(path) as im:
        rgb = im.convert("RGB")
        arr = np.array(rgb)
    if arr.ndim != 3 or arr.shape[2] != 3:
        raise ImageInputError(f"expected an HxWx3 RGB image, got shape {arr.shape}")
    return arr


def _collect_images(root: str) -> list[str]:
    found: list[str] = []
    for dirpath, _dirs, files in os.walk(root):
        for name in sorted(files):
            if name.startswith(".") or name.startswith("__MACOSX"):
                continue
            if name.lower().endswith(IMAGE_EXTS):
                found.append(os.path.join(dirpath, name))
    return found


def prepare_image(cfg, work_dir: str) -> tuple[np.ndarray, ImageReport]:
    os.makedirs(work_dir, exist_ok=True)
    url = cfg.image_url or cfg.image_zip_url
    if not url:
        raise ImageInputError("image_url is required")
    dest = os.path.join(work_dir, "download.bin")
    path, content_type = _download(url, dest)
    slipped = 0
    source = url
    if _looks_like_zip(path, content_type, url) or cfg.image_zip_url:
        extract_dir = os.path.join(work_dir, "unzipped")
        slipped = _extract(path, extract_dir)
        images = _collect_images(extract_dir)
        if not images:
            raise ImageInputError("zip did not contain a usable image")
        if len(images) > 1:
            log.warning("zip contained %s images; using the first one: %s", len(images), images[0])
        path = images[0]
        source = f"zip:{url}"
    else:
        ext = CONTENT_TYPE_EXT.get((content_type or "").split(";")[0].strip().lower())
        if ext:
            named = os.path.join(work_dir, "input" + ext)
            os.replace(path, named)
            path = named
        parsed = urlparse(url)
        suffix = os.path.splitext(parsed.path)[1].lower()
        if suffix in IMAGE_EXTS and not path.lower().endswith(suffix):
            named = os.path.join(work_dir, "input" + suffix)
            os.replace(path, named)
            path = named

    ok, err = validate_image(path)
    if not ok:
        raise ImageInputError(err or "invalid start image")
    arr = load_rgb_numpy(path)
    report = ImageReport(
        source=source,
        path=path,
        width=int(arr.shape[1]),
        height=int(arr.shape[0]),
        skipped_zip_slip=slipped,
    )
    if slipped:
        report.warnings.append(f"skipped {slipped} zip member(s) that would have escaped the extract directory")
    return arr, report
