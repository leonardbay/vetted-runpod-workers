"""Fetch, unpack and validate images (zip-slip and decompression-bomb safe).

This module does not write LoRA sidecar .txt files. Batch results go into a
JSON manifest, not into per-image caption sidecars.
"""

from __future__ import annotations

import base64
import binascii
import logging
import os
import tarfile
import zipfile
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse, unquote

import requests
from PIL import Image, ImageFile, UnidentifiedImageError

from .paths import packaged_examples_dir
from .secret_utils import redact

log = logging.getLogger(__name__)

MAX_DOWNLOAD_BYTES = 2 * 2**30
MAX_UNPACKED_BYTES = 2 * 2**30
MAX_IMAGE_BYTES = 40 * 2**20  # 40 MiB per file
MAX_IMAGE_PIXELS = 40_000_000  # 40 megapixels (decode guard, not the VLM budget)
MAX_PDF_PAGES = 32
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff")
PDF_EXTS = (".pdf",)
CONTENT_TYPE_EXT = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "image/bmp": ".bmp",
    "image/tiff": ".tiff",
    "application/pdf": ".pdf",
}


class MediaError(ValueError):
    pass


@dataclass
class MediaItem:
    name: str
    path: str
    source: str
    kind: str = "image"  # image | pdf-page | video


@dataclass
class MediaReport:
    source: str
    images_found: int = 0
    images_used: int = 0
    read_errors: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    example_files: list[str] = field(default_factory=list)
    images_dir: str = ""
    items: list[MediaItem] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "images_found": self.images_found,
            "images_used": self.images_used,
            "read_errors": self.read_errors[:20],
            "skipped": self.skipped[:20],
            "example_files": self.example_files[:8],
            "images_dir": self.images_dir,
        }

    @property
    def image_paths(self) -> list[str]:
        return [it.path for it in self.items]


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


def _is_junk(name: str) -> bool:
    base = os.path.basename(name)
    rel = name.replace("\\", "/")
    return base.startswith(".") or base.startswith("__MACOSX") or "/__MACOSX/" in rel or base == "Thumbs.db"


def _download(url: str, dest: str, limit: int = MAX_DOWNLOAD_BYTES) -> tuple[str, str]:
    log.info("downloading media")
    with requests.get(url, stream=True, timeout=(15, 300), allow_redirects=True) as r:
        if r.status_code != 200:
            raise MediaError(f"download returned HTTP {r.status_code}")
        size = 0
        with open(dest, "wb") as f:
            for chunk in r.iter_content(chunk_size=1 << 20):
                size += len(chunk)
                if size > limit:
                    raise MediaError(f"download is larger than {limit} bytes")
                f.write(chunk)
        return dest, r.headers.get("Content-Type", "")


def _extract(archive: str, dest: str) -> int:
    """Extract a zip/tar into dest. Returns the number of members skipped as zip-slip."""
    os.makedirs(dest, exist_ok=True)
    total = 0
    slipped = 0
    if zipfile.is_zipfile(archive):
        with zipfile.ZipFile(archive) as z:
            for m in z.infolist():
                if m.is_dir():
                    continue
                total += max(m.file_size, 0)
                if total > MAX_UNPACKED_BYTES:
                    raise MediaError("dataset archive unpacks to more than 2 GiB")
                target = _safe_member(dest, m.filename)
                if target is None:
                    slipped += 1
                    log.warning("zip-slip member skipped: %s", m.filename)
                    continue
                os.makedirs(os.path.dirname(target), exist_ok=True)
                written = 0
                with z.open(m) as src, open(target, "wb") as out:
                    while True:
                        chunk = src.read(1 << 20)
                        if not chunk:
                            break
                        written += len(chunk)
                        if written > MAX_UNPACKED_BYTES:
                            raise MediaError("dataset archive unpacks to more than 2 GiB")
                        out.write(chunk)
        return slipped
    try:
        with tarfile.open(archive) as t:
            for m in t.getmembers():
                if not m.isfile():
                    continue
                total += max(m.size, 0)
                if total > MAX_UNPACKED_BYTES:
                    raise MediaError("dataset archive unpacks to more than 2 GiB")
                target = _safe_member(dest, m.name)
                if target is None:
                    slipped += 1
                    log.warning("tar-slip member skipped: %s", m.name)
                    continue
                os.makedirs(os.path.dirname(target), exist_ok=True)
                src = t.extractfile(m)
                if src is None:
                    continue
                written = 0
                with src, open(target, "wb") as out:
                    while True:
                        chunk = src.read(1 << 20)
                        if not chunk:
                            break
                        written += len(chunk)
                        if written > MAX_UNPACKED_BYTES:
                            raise MediaError("dataset archive unpacks to more than 2 GiB")
                        out.write(chunk)
    except tarfile.ReadError as exc:
        raise MediaError("dataset_url must point to a .zip or .tar(.gz) archive") from exc
    return slipped


def collect_media(root: str) -> list[str]:
    out: list[str] = []
    for dirpath, dirnames, files in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith((".", "__MACOSX"))]
        for f in files:
            if _is_junk(f) or not f.lower().endswith(IMAGE_EXTS + PDF_EXTS):
                continue
            out.append(os.path.join(dirpath, f))
    out.sort()
    return out


def validate_image(path: str) -> tuple[bool, str | None]:
    """Open the image under our pixel/byte limits before it reaches the processor."""
    try:
        size = os.path.getsize(path)
    except OSError as exc:
        return False, f"{os.path.basename(path)}: {exc}"
    if size > MAX_IMAGE_BYTES:
        return False, f"{os.path.basename(path)}: {size} bytes exceeds the {MAX_IMAGE_BYTES} byte limit"
    if size < 32:
        return False, f"{os.path.basename(path)}: file is too small to be an image"
    previous = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
    previous_trunc = ImageFile.LOAD_TRUNCATED_IMAGES
    ImageFile.LOAD_TRUNCATED_IMAGES = False
    try:
        with Image.open(path) as im:
            im.verify()
        with Image.open(path) as im:
            w, h = im.size
            pixels = int(w) * int(h)
            if pixels > MAX_IMAGE_PIXELS:
                return False, f"{os.path.basename(path)}: {w}x{h} exceeds the {MAX_IMAGE_PIXELS} pixel limit"
            im.load()
        return True, None
    except Image.DecompressionBombError as exc:
        return False, f"{os.path.basename(path)}: rejected as a decompression bomb ({exc})"
    except UnidentifiedImageError:
        return False, f"{os.path.basename(path)}: not a recognizable image"
    except Exception as exc:
        return False, f"{os.path.basename(path)}: {exc}"
    finally:
        Image.MAX_IMAGE_PIXELS = previous
        ImageFile.LOAD_TRUNCATED_IMAGES = previous_trunc


def _guess_ext(url: str, content_type: str, data_head: bytes) -> str:
    parsed = urlparse(url)
    suffix = os.path.splitext(parsed.path)[1].lower()
    if suffix in IMAGE_EXTS + PDF_EXTS:
        return suffix
    ctype = (content_type or "").split(";")[0].strip().lower()
    if ctype in CONTENT_TYPE_EXT:
        return CONTENT_TYPE_EXT[ctype]
    if data_head.startswith(b"\x89PNG"):
        return ".png"
    if data_head.startswith(b"\xff\xd8"):
        return ".jpg"
    if data_head.startswith(b"RIFF") and b"WEBP" in data_head[:16]:
        return ".webp"
    if data_head.startswith(b"GIF8"):
        return ".gif"
    if data_head.startswith(b"%PDF"):
        return ".pdf"
    return ".jpg"


def decode_data_url(data_url: str, dest_dir: str, name: str = "input") -> str:
    """Write a data:image/...;base64,... URL to dest_dir and return the path."""
    if not data_url.lower().startswith("data:"):
        raise MediaError("not a data-URL")
    try:
        header, b64 = data_url.split(",", 1)
    except ValueError as exc:
        raise MediaError("malformed data-URL") from exc
    mime = "image/png"
    if ":" in header:
        mime = header.split(":", 1)[1].split(";")[0].strip().lower() or mime
    try:
        raw = base64.b64decode(b64, validate=False)
    except (binascii.Error, ValueError) as exc:
        raise MediaError("malformed data-URL (base64)") from exc
    if len(raw) > MAX_IMAGE_BYTES:
        raise MediaError(f"data-URL exceeds the {MAX_IMAGE_BYTES} byte limit")
    ext = CONTENT_TYPE_EXT.get(mime, ".png" if "png" in mime else ".bin")
    os.makedirs(dest_dir, exist_ok=True)
    dest = os.path.join(dest_dir, f"{name}{ext}")
    # Avoid clobbering if the same dest_dir is reused for many parts.
    if os.path.exists(dest):
        i = 2
        while os.path.exists(os.path.join(dest_dir, f"{name}-{i}{ext}")):
            i += 1
        dest = os.path.join(dest_dir, f"{name}-{i}{ext}")
    with open(dest, "wb") as f:
        f.write(raw)
    return dest


def resolve_packaged_path(url: str) -> str | None:
    raw = url
    if raw.startswith("file://"):
        raw = unquote(urlparse(raw).path)
    if raw.startswith("examples/"):
        root = packaged_examples_dir()
        if not root:
            return None
        candidate = os.path.realpath(os.path.join(root, raw[len("examples/"):]))
        if candidate.startswith(os.path.realpath(root) + os.sep) and os.path.isfile(candidate):
            return candidate
        return None
    if raw.startswith("/app/examples/"):
        candidate = os.path.realpath(raw)
        if candidate.startswith("/app/examples/") and os.path.isfile(candidate):
            return candidate
        # When running from the repo tree, map /app/examples -> packaged examples.
        root = packaged_examples_dir()
        if root:
            mapped = os.path.realpath(os.path.join(root, raw[len("/app/examples/"):]))
            if mapped.startswith(os.path.realpath(root) + os.sep) and os.path.isfile(mapped):
                return mapped
    return None


def materialize_url(url: str, dest_dir: str, name: str, limit: int = MAX_IMAGE_BYTES) -> str:
    """Download, decode, or copy a URL into dest_dir. Returns a local file path."""
    os.makedirs(dest_dir, exist_ok=True)
    if url.lower().startswith("data:"):
        return decode_data_url(url, dest_dir, name=name)
    packaged = resolve_packaged_path(url)
    if packaged:
        ext = os.path.splitext(packaged)[1] or ".bin"
        dest = os.path.join(dest_dir, f"{name}{ext}")
        with open(packaged, "rb") as src, open(dest, "wb") as out:
            out.write(src.read())
        return dest
    if not url.lower().startswith(("http://", "https://")):
        raise MediaError("only http(s) URLs, data-URLs, or packaged examples/ paths are allowed")
    tmp = os.path.join(dest_dir, f"{name}.download")
    try:
        _, ctype = _download(url, tmp, limit=limit)
    except MediaError:
        raise
    except Exception as exc:
        raise MediaError(f"failed to download: {redact(str(exc)).splitlines()[0][:300]}") from exc
    with open(tmp, "rb") as f:
        head = f.read(16)
    ext = _guess_ext(url, ctype, head)
    dest = os.path.join(dest_dir, f"{name}{ext}")
    os.replace(tmp, dest)
    return dest


def render_pdf_pages(pdf_path: str, dest_dir: str, stem: str) -> tuple[list[str], list[str]]:
    """Render PDF pages to PNG. Returns (paths, warnings)."""
    warnings: list[str] = []
    try:
        import pypdfium2 as pdfium
    except ImportError:
        raise MediaError(
            f"{os.path.basename(pdf_path)} is a PDF, but pypdfium2 is not installed in this image"
        )
    os.makedirs(dest_dir, exist_ok=True)
    try:
        doc = pdfium.PdfDocument(pdf_path)
    except Exception as exc:
        raise MediaError(f"{os.path.basename(pdf_path)}: cannot open PDF ({exc})") from exc
    n = len(doc)
    if n == 0:
        raise MediaError(f"{os.path.basename(pdf_path)}: PDF has no pages")
    if n > MAX_PDF_PAGES:
        warnings.append(f"{os.path.basename(pdf_path)}: only the first {MAX_PDF_PAGES} of {n} pages will be used")
        n = MAX_PDF_PAGES
    paths: list[str] = []
    try:
        for i in range(n):
            page = doc[i]
            # ~144 dpi-ish: scale 2.0 on a typical page is plenty for OCR and stays under the pixel budget.
            bitmap = page.render(scale=2.0)
            pil = bitmap.to_pil().convert("RGB")
            out = os.path.join(dest_dir, f"{stem}-page-{i + 1:03d}.png")
            pil.save(out, format="PNG")
            paths.append(out)
    finally:
        doc.close()
    return paths, warnings


def _accept_file(path: str, dest_pages_dir: str, name: str, report: MediaReport, source: str) -> None:
    ext = os.path.splitext(path)[1].lower()
    if ext in PDF_EXTS:
        try:
            pages, warns = render_pdf_pages(path, dest_pages_dir, stem=name)
        except MediaError as exc:
            report.read_errors.append(str(exc))
            return
        report.warnings.extend(warns)
        for page in pages:
            ok, err = validate_image(page)
            if not ok:
                report.read_errors.append(err or os.path.basename(page))
                continue
            report.items.append(MediaItem(name=os.path.basename(page), path=page, source=source, kind="pdf-page"))
        return
    ok, err = validate_image(path)
    if not ok:
        report.read_errors.append(err or os.path.basename(path))
        return
    report.items.append(MediaItem(name=os.path.relpath(path, report.images_dir) if report.images_dir and path.startswith(report.images_dir) else os.path.basename(path), path=path, source=source, kind="image"))


def prepare_batch(dataset_url: str, work: str) -> MediaReport:
    images_dir = os.path.join(work, "images")
    os.makedirs(images_dir, exist_ok=True)
    archive_dest = os.path.join(work, "dataset.bin")
    packaged = resolve_packaged_path(dataset_url)
    if packaged:
        archive_dest = packaged
    else:
        try:
            _download(dataset_url, archive_dest, limit=MAX_DOWNLOAD_BYTES)
        except MediaError:
            raise
        except Exception as exc:
            raise MediaError(f"failed to download dataset_url: {redact(str(exc)).splitlines()[0][:300]}") from exc

    raw_dir = os.path.join(work, "archive")
    slipped = _extract(archive_dest, raw_dir)
    if archive_dest == os.path.join(work, "dataset.bin"):
        try:
            os.remove(archive_dest)
        except OSError:
            pass

    found = collect_media(raw_dir)
    report = MediaReport(source=dataset_url, images_found=len(found), images_dir=images_dir)
    if slipped:
        report.warnings.append(f"{slipped} archive member(s) were skipped as zip-slip")
    if not found:
        raise MediaError("no jpg/jpeg/png/webp (or PDF) files found in the archive")

    for path in found:
        rel = os.path.relpath(path, raw_dir)
        dest = os.path.join(images_dir, rel)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        os.replace(path, dest)
        stem = os.path.splitext(os.path.basename(rel))[0]
        _accept_file(dest, os.path.join(images_dir, os.path.dirname(rel)), stem, report, source=rel)

    report.images_used = len(report.items)
    report.example_files = [it.name for it in report.items[:8]]
    if not report.items:
        raise MediaError(
            "no usable images remained after validation "
            f"({len(report.read_errors)} rejected for size, pixels, or format)"
        )
    log.info("batch ready: %s images", len(report.items))
    return report


def materialize_single_urls(urls: list[str], work: str, source_label: str = "image_url") -> MediaReport:
    images_dir = os.path.join(work, "images")
    os.makedirs(images_dir, exist_ok=True)
    report = MediaReport(source=source_label, images_dir=images_dir)
    for i, url in enumerate(urls, start=1):
        name = f"input-{i:03d}"
        try:
            path = materialize_url(url, images_dir, name=name, limit=MAX_IMAGE_BYTES)
        except MediaError as exc:
            report.read_errors.append(str(exc))
            continue
        report.images_found += 1
        _accept_file(path, images_dir, name, report, source=url[:80])
    report.images_used = len(report.items)
    report.example_files = [it.name for it in report.items[:8]]
    if not report.items:
        raise MediaError(
            "no usable images could be loaded "
            f"({len(report.read_errors)} error(s))"
        )
    return report


def to_data_url(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    mime = {
        ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
        ".webp": "image/webp", ".gif": "image/gif", ".bmp": "image/bmp",
        ".tif": "image/tiff", ".tiff": "image/tiff",
    }.get(ext, "image/png")
    with open(path, "rb") as f:
        raw = f.read()
    return f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"
