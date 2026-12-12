"""Pretrained GPT-SoVITS weights: download at job start, cache on the network volume if attached.

Public catalog: lj1995/GPT-SoVITS (no Hugging Face token required). Weights are never baked
into the image. The cache mirrors GPT_SoVITS/pretrained_models/.
"""

from __future__ import annotations

import logging
import os
import shutil
import time
from typing import Any

from .paths import GSV_DIR, model_cache_dir
from .secret_utils import redact

log = logging.getLogger(__name__)

HF_REPO = "lj1995/GPT-SoVITS"
G2PW_REPO = "XXXXRT/GPT-SoVITS-Pretrained"
G2PW_ZIP = "G2PWModel.zip"

# Expected sizes from the Researcher spec (bytes). Used to reject truncated downloads.
SIZES: dict[str, int] = {
    "chinese-hubert-base/pytorch_model.bin": 188_811_417,
    "chinese-roberta-wwm-ext-large/pytorch_model.bin": 651_225_145,
    "s1v3.ckpt": 155_284_856,
    "v2Pro/s2Gv2ProPlus.pth": 200_125_741,
    "v2Pro/s2Dv2ProPlus.pth": 126_432_639,
    "v2Pro/s2Gv2Pro.pth": 200_125_741,  # same order of magnitude; checked loosely if missing
    "v2Pro/s2Dv2Pro.pth": 126_432_639,
    "sv/pretrained_eres2netv2w24s4ep4.ckpt": 107_528_697,
    "gsv-v5-pretrained/s2Gv5turbo.pth": 766_406_144,
    "gsv-v5-pretrained/vocoder.pth": 57_761_163,
    "gsv-v4-pretrained/vocoder.pth": 57_761_163,
}

# Folders that must be present in full (config + tokenizer + weights).
FOLDERS = (
    "chinese-hubert-base",
    "chinese-roberta-wwm-ext-large",
)

# Files required for every supported version.
COMMON_FILES = (
    "s1v3.ckpt",
)

VERSION_FILES: dict[str, tuple[str, ...]] = {
    "v2ProPlus": (
        "v2Pro/s2Gv2ProPlus.pth",
        "v2Pro/s2Dv2ProPlus.pth",
        "sv/pretrained_eres2netv2w24s4ep4.ckpt",
    ),
    "v2Pro": (
        "v2Pro/s2Gv2Pro.pth",
        "v2Pro/s2Dv2Pro.pth",
        "sv/pretrained_eres2netv2w24s4ep4.ckpt",
    ),
    "v5turbo": (
        "gsv-v5-pretrained/s2Gv5turbo.pth",
        "gsv-v5-pretrained/vocoder.pth",
    ),
    "v4": (
        "gsv-v4-pretrained/s2Gv4.pth",
        "gsv-v4-pretrained/vocoder.pth",
    ),
}

PRETRAINED_SOVITS = {
    "v2ProPlus": "v2Pro/s2Gv2ProPlus.pth",
    "v2Pro": "v2Pro/s2Gv2Pro.pth",
    "v5turbo": "gsv-v5-pretrained/s2Gv5turbo.pth",
    "v4": "gsv-v4-pretrained/s2Gv4.pth",
}
PRETRAINED_GPT = {v: "s1v3.ckpt" for v in PRETRAINED_SOVITS}
SV_PATH = "sv/pretrained_eres2netv2w24s4ep4.ckpt"
HUBERT_DIR = "chinese-hubert-base"
BERT_DIR = "chinese-roberta-wwm-ext-large"


class ModelError(RuntimeError):
    pass


def required_files(version: str, language: str = "en") -> list[str]:
    files = list(COMMON_FILES) + list(VERSION_FILES[version])
    return files


def required_folders(version: str, language: str = "en") -> list[str]:
    return list(FOLDERS)


def _needed(version: str, language: str) -> list[str]:
    return required_folders(version, language) + required_files(version, language)


def check_access(cfg, token: str | None = None) -> dict[str, Any]:
    """Metadata-only check (no weights) that every component is reachable without a token."""
    from huggingface_hub import get_hf_file_metadata, hf_hub_url

    out: dict[str, Any] = {}
    for name in _needed(cfg.version, cfg.language):
        try:
            if name in FOLDERS:
                # Probe the main weight inside the folder.
                probe = f"{name}/pytorch_model.bin"
            else:
                probe = name
            meta = get_hf_file_metadata(hf_hub_url(HF_REPO, probe), token=token)
            size = meta.size or 0
            expected = SIZES.get(probe)
            rec: dict[str, Any] = {"ok": True, "repo": HF_REPO, "file": probe,
                                   "size_gb": round(size / 1e9, 3)}
            if expected and size and size != expected:
                rec["size_warning"] = f"expected {expected} bytes, Hub reports {size}"
            out[name] = rec
        except Exception as exc:
            msg = redact(str(exc)).splitlines()[0][:240]
            out[name] = {"ok": False, "error": msg}
    return out


def _verify_size(path: str, rel: str) -> None:
    expected = SIZES.get(rel)
    if not expected:
        if not os.path.isfile(path) or os.path.getsize(path) < 1024:
            raise ModelError(f"{rel} is missing or empty")
        return
    size = os.path.getsize(path)
    if size == expected:
        return
    if size < int(expected * 0.9):
        raise ModelError(
            f"{rel} is {size} bytes, expected {expected}; download looks truncated, will retry after deleting it"
        )
    log.warning("%s is %s bytes (expected %s); keeping it", rel, size, expected)


def _hf_file(repo: str, filename: str, dest_dir: str, token: str | None) -> str:
    from huggingface_hub import hf_hub_download

    os.makedirs(dest_dir, exist_ok=True)
    dest = os.path.join(dest_dir, filename)
    parent = os.path.dirname(dest)
    os.makedirs(parent, exist_ok=True)
    if os.path.isfile(dest):
        try:
            _verify_size(dest, filename)
            return dest
        except ModelError:
            log.warning("removing incomplete %s", dest)
            os.remove(dest)
    path = hf_hub_download(repo_id=repo, filename=filename, local_dir=dest_dir, token=token)
    # hf_hub_download with local_dir writes dest_dir/filename.
    if os.path.isfile(dest) and os.path.realpath(path) != os.path.realpath(dest):
        shutil.copy2(path, dest)
    _verify_size(dest, filename)
    return dest


def _hf_folder(repo: str, folder: str, dest_dir: str, token: str | None) -> str:
    from huggingface_hub import snapshot_download

    target = os.path.join(dest_dir, folder)
    probe = os.path.join(target, "pytorch_model.bin")
    if os.path.isfile(probe):
        try:
            _verify_size(probe, f"{folder}/pytorch_model.bin")
            return target
        except ModelError:
            log.warning("removing incomplete folder %s", target)
            shutil.rmtree(target, ignore_errors=True)
    snapshot_download(
        repo_id=repo,
        allow_patterns=[f"{folder}/*"],
        local_dir=dest_dir,
        token=token,
    )
    if not os.path.isfile(probe):
        raise ModelError(f"{folder}/pytorch_model.bin was not downloaded")
    _verify_size(probe, f"{folder}/pytorch_model.bin")
    return target


def _link_pretrained(cache: str) -> str:
    """Make GPT_SoVITS/pretrained_models point at the cache (same layout as the HF repo)."""
    dest = os.path.join(GSV_DIR, "GPT_SoVITS", "pretrained_models")
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if os.path.islink(dest) or os.path.isfile(dest):
        os.unlink(dest)
    elif os.path.isdir(dest):
        # Official clone may ship empty placeholder dirs; replace with the cache.
        if dest != cache and os.path.realpath(dest) != os.path.realpath(cache):
            shutil.rmtree(dest)
    if os.path.realpath(dest) != os.path.realpath(cache):
        os.symlink(cache, dest)
    return dest


def ensure_models(cfg, token: str | None, progress=None) -> tuple[dict[str, str], dict[str, Any]]:
    """Download every component (cached). Returns name -> local path and timing info."""
    cache = model_cache_dir()
    os.makedirs(cache, exist_ok=True)
    if not os.path.isdir(os.path.dirname(os.path.join(GSV_DIR, "GPT_SoVITS"))):
        raise ModelError(f"GPT-SoVITS install not found at {GSV_DIR}")
    t0 = time.time()
    paths: dict[str, str] = {}
    needed = _needed(cfg.version, cfg.language)
    for i, name in enumerate(needed, start=1):
        if progress:
            progress({"stage": "downloading_models", "item": name, "index": i, "total": len(needed)})
        if name in FOLDERS:
            paths[name] = _hf_folder(HF_REPO, name, cache, token)
        else:
            paths[name] = _hf_file(HF_REPO, name, cache, token)

    if cfg.language == "zh":
        # G2PW is only required for Chinese TTS; skip on the English smoke test.
        try:
            g2pw_dir = _ensure_g2pw(cache, token)
            paths["G2PWModel"] = g2pw_dir
        except Exception as exc:
            log.warning("G2PW download failed (Chinese G2P may fall back): %s", redact(str(exc))[:200])

    pretrained = _link_pretrained(cache)
    elapsed = round(time.time() - t0, 1)
    info = {
        "cache_dir": cache,
        "pretrained_models": pretrained,
        "download_seconds": elapsed,
        "files": {k: os.path.getsize(v) if os.path.isfile(v) else "dir" for k, v in paths.items()},
    }
    return paths, info


def _ensure_g2pw(cache: str, token: str | None) -> str:
    from huggingface_hub import hf_hub_download

    dest = os.path.join(GSV_DIR, "GPT_SoVITS", "text", "G2PWModel")
    marker = os.path.join(dest, "config.py") if False else dest
    if os.path.isdir(dest) and os.listdir(dest):
        return dest
    work = os.path.join(cache, "_g2pw")
    os.makedirs(work, exist_ok=True)
    zip_path = hf_hub_download(repo_id=G2PW_REPO, filename=G2PW_ZIP, local_dir=work, token=token)
    import zipfile
    os.makedirs(dest, exist_ok=True)
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(work)
    # Accept either G2PWModel/ inside the zip or a flat extract.
    inner = os.path.join(work, "G2PWModel")
    src = inner if os.path.isdir(inner) else work
    if os.path.isdir(dest):
        shutil.rmtree(dest, ignore_errors=True)
    shutil.copytree(src, dest)
    return dest


def local_pretrained(cache: str, rel: str) -> str:
    return os.path.join(cache, rel)


def sovits_pretrained_rel(version: str) -> str:
    return PRETRAINED_SOVITS[version]


def gpt_pretrained_rel(version: str) -> str:
    return PRETRAINED_GPT[version]
