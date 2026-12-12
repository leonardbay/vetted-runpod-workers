"""Fetch, unpack and validate training audio; build the official GPT-SoVITS .list file."""

from __future__ import annotations

import logging
import os
import re
import shutil
import tarfile
import wave
import zipfile
from dataclasses import dataclass, field
from typing import Any

import requests

from .secret_utils import redact

log = logging.getLogger(__name__)

AUDIO_EXTS = (".wav", ".flac", ".mp3", ".ogg", ".wave")
LIST_NAME = re.compile(r".*\.list$", re.I)
MAX_DOWNLOAD_BYTES = 2 * 2**30
MAX_UNPACKED_BYTES = 2 * 2**30
# Official recommendation: 2–15 s clips.
MIN_SEC = 2.0
MAX_SEC = 15.0


class DatasetError(ValueError):
    pass


@dataclass
class Clip:
    src_path: str
    dest_name: str
    text: str
    language: str
    duration_s: float | None = None


@dataclass
class DatasetReport:
    source: str
    clips_found: int = 0
    clips_used: int = 0
    total_seconds: float = 0.0
    language: str = ""
    speaker_name: str = ""
    list_path: str = ""
    wavs_dir: str = ""
    captions_from_list: int = 0
    captions_from_txt: int = 0
    skipped: list[str] = field(default_factory=list)
    example_lines: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        d = dict(self.__dict__)
        d["skipped"] = self.skipped[:20]
        return d


def _download(url: str, dest: str) -> str:
    log.info("downloading dataset archive")
    with requests.get(url, stream=True, timeout=(15, 300), allow_redirects=True) as r:
        if r.status_code != 200:
            raise DatasetError(f"dataset_url returned HTTP {r.status_code}")
        size = 0
        with open(dest, "wb") as f:
            for chunk in r.iter_content(chunk_size=1 << 20):
                size += len(chunk)
                if size > MAX_DOWNLOAD_BYTES:
                    raise DatasetError("dataset archive is larger than 2 GiB")
                f.write(chunk)
    return dest


def _safe_member(base: str, name: str) -> str | None:
    # Zip-slip: refuse members that would escape dest (including names with .. or abs paths).
    target = os.path.realpath(os.path.join(base, name))
    root = os.path.realpath(base)
    if not target.startswith(root + os.sep) and target != root:
        return None
    return target


def _extract(archive: str, dest: str) -> None:
    os.makedirs(dest, exist_ok=True)
    total = 0
    if zipfile.is_zipfile(archive):
        with zipfile.ZipFile(archive) as z:
            for m in z.infolist():
                if m.is_dir():
                    continue
                total += m.file_size
                if total > MAX_UNPACKED_BYTES:
                    raise DatasetError("dataset archive unpacks to more than 2 GiB")
                target = _safe_member(dest, m.filename)
                if target is None:
                    continue
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with z.open(m) as src, open(target, "wb") as out:
                    shutil.copyfileobj(src, out)
        return
    try:
        with tarfile.open(archive) as t:
            for m in t.getmembers():
                if not m.isfile():
                    continue
                total += m.size
                if total > MAX_UNPACKED_BYTES:
                    raise DatasetError("dataset archive unpacks to more than 2 GiB")
                target = _safe_member(dest, m.name)
                if target is None:
                    continue
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with t.extractfile(m) as src, open(target, "wb") as out:
                    shutil.copyfileobj(src, out)
    except tarfile.ReadError as exc:
        raise DatasetError("dataset_url must point to a .zip or .tar(.gz) archive") from exc


def _is_junk(name: str) -> bool:
    base = os.path.basename(name)
    rel = name.replace("\\", "/")
    return base.startswith(".") or base.startswith("__MACOSX") or "/__MACOSX/" in rel


def _duration_seconds(path: str) -> float | None:
    low = path.lower()
    if low.endswith((".wav", ".wave")):
        try:
            with wave.open(path, "rb") as w:
                frames = w.getnframes()
                rate = w.getframerate() or 1
                return frames / float(rate)
        except Exception:
            return None
    try:
        import soundfile as sf
        info = sf.info(path)
        if info.samplerate:
            return float(info.frames) / float(info.samplerate)
    except Exception:
        pass
    return None


def _read_txt(path: str) -> str | None:
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8", errors="replace") as fh:
        text = re.sub(r"\s+", " ", fh.read()).strip()
    return text or None


def _collect_audio(root: str) -> list[str]:
    out: list[str] = []
    for dirpath, dirnames, files in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith((".", "__MACOSX"))]
        for f in files:
            if _is_junk(f) or not f.lower().endswith(AUDIO_EXTS):
                continue
            out.append(os.path.join(dirpath, f))
    out.sort()
    return out


def _collect_lists(root: str) -> list[str]:
    out: list[str] = []
    for dirpath, dirnames, files in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith((".", "__MACOSX"))]
        for f in files:
            if _is_junk(f):
                continue
            if f.lower() in {"dataset.list", "wav.list"} or LIST_NAME.match(f):
                out.append(os.path.join(dirpath, f))
    out.sort()
    return out


def _parse_list_line(line: str) -> tuple[str, str, str, str] | None:
    # Official format: wav_path|speaker_name|language|text
    parts = line.split("|")
    if len(parts) < 4:
        return None
    wav, speaker, language, text = parts[0], parts[1], parts[2], "|".join(parts[3:])
    wav, speaker, language, text = wav.strip(), speaker.strip(), language.strip(), text.strip()
    if not wav or not text:
        return None
    return wav, speaker, language, text


def _resolve_wav(root: str, wav_name: str) -> str | None:
    if os.path.isabs(wav_name) and os.path.isfile(wav_name):
        # Only accept absolute paths that landed inside the extract root.
        real = os.path.realpath(wav_name)
        if real.startswith(os.path.realpath(root) + os.sep):
            return real
        return None
    cand = os.path.join(root, wav_name)
    if os.path.isfile(cand):
        return cand
    # Search by basename as a fallback (user zipped a flat folder but listed wavs/001.wav).
    base = os.path.basename(wav_name)
    hits = []
    for dirpath, dirnames, files in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith((".", "__MACOSX"))]
        if base in files:
            hits.append(os.path.join(dirpath, base))
    if len(hits) == 1:
        return hits[0]
    return None


def prepare_dataset(cfg, work: str) -> DatasetReport:
    """Download the archive, build an official .list, copy clips into work/wavs/."""
    extract = os.path.join(work, "extract")
    wavs_dir = os.path.join(work, "wavs")
    os.makedirs(extract, exist_ok=True)
    os.makedirs(wavs_dir, exist_ok=True)
    archive = os.path.join(work, "dataset.bin")
    _download(cfg.dataset_url, archive)
    _extract(archive, extract)
    try:
        os.remove(archive)
    except OSError:
        pass

    report = DatasetReport(
        source=cfg.dataset_url.split("?")[0],
        language=cfg.language,
        speaker_name=cfg.speaker_name,
        wavs_dir=wavs_dir,
    )

    list_files = _collect_lists(extract)
    audio_files = _collect_audio(extract)
    report.clips_found = len(audio_files)
    clips: list[Clip] = []

    if list_files:
        # Prefer a file literally named dataset.list when several .list files exist.
        preferred = [p for p in list_files if os.path.basename(p).lower() == "dataset.list"]
        list_path = preferred[0] if preferred else list_files[0]
        with open(list_path, encoding="utf-8", errors="replace") as fh:
            raw_lines = [ln.strip() for ln in fh if ln.strip() and not ln.strip().startswith("#")]
        for ln in raw_lines:
            parsed = _parse_list_line(ln)
            if not parsed:
                report.skipped.append(f"bad .list line: {ln[:80]}")
                continue
            wav_name, speaker, language, text = parsed
            src = _resolve_wav(extract, wav_name)
            if src is None:
                report.skipped.append(f"missing audio for .list entry: {wav_name}")
                continue
            lang = (language or cfg.language).strip() or cfg.language
            clips.append(Clip(src_path=src, dest_name="", text=text, language=lang.lower()))
            report.captions_from_list += 1
            if speaker and speaker != cfg.speaker_name:
                warn = (
                    f".list speaker {speaker!r} was replaced with speaker_name={cfg.speaker_name!r}"
                )
                if warn not in report.warnings:
                    report.warnings.append(warn)
    else:
        for src in audio_files:
            text = _read_txt(os.path.splitext(src)[0] + ".txt")
            if not text:
                report.skipped.append(f"no caption for {os.path.basename(src)}")
                continue
            clips.append(Clip(src_path=src, dest_name="", text=text, language=cfg.language))
            report.captions_from_txt += 1

    if not clips:
        raise DatasetError(
            "no usable clips: add an official .list (wav_path|speaker|language|text) "
            "or a same-name .txt caption next to each wav/flac/mp3"
        )

    list_lines: list[str] = []
    total = 0.0
    known = 0
    for i, clip in enumerate(clips, start=1):
        ext = os.path.splitext(clip.src_path)[1].lower() or ".wav"
        dest_name = f"{i:04d}{ext}"
        dest = os.path.join(wavs_dir, dest_name)
        shutil.copy2(clip.src_path, dest)
        dur = _duration_seconds(dest)
        clip.dest_name = dest_name
        clip.duration_s = dur
        if dur is not None:
            total += dur
            known += 1
            if dur < MIN_SEC or dur > MAX_SEC:
                report.warnings.append(
                    f"{dest_name} is {dur:.1f}s; official fine-tune clips are usually 2–15 s"
                )
        # Official scripts join inp_wav_dir + wav_name, so the list uses the basename only.
        # Text must not be empty; avoid '|' only by replacing it (split would break).
        text = clip.text.replace("|", " ").strip()
        lang = clip.language if clip.language in {"zh", "ja", "en", "ko", "yue"} else cfg.language
        list_lines.append(f"{dest_name}|{cfg.speaker_name}|{lang}|{text}")

    list_path = os.path.join(work, "dataset.list")
    with open(list_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(list_lines) + "\n")

    report.clips_used = len(clips)
    report.total_seconds = round(total, 2)
    report.list_path = list_path
    report.example_lines = list_lines[:3]
    if known and total < 20:
        report.warnings.append(
            f"only {total:.1f}s of audio; official few-shot fine-tunes usually start from ~1 minute of clean speech"
        )
    if report.skipped:
        report.warnings.append(f"skipped {len(report.skipped)} file(s) or .list line(s)")
    return report
