"""Model-id / revision rules and on-disk weight cache.

No GPU and no Hugging Face downloads happen at import time. ``ensure_weights``
is the only function that talks to the Hub, and unit tests can stub it.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Callable

from .paths import (
    DEFAULT_MODEL_ID,
    DEFAULT_MODEL_REVISION,
    DEFAULT_MODEL_REVISION_NAME,
    models_root,
)

# Pinned public EXL3 revisions from the worker spec (checked 23.11.2026).
# Keys are (repo.lower(), revision.lower()) -> commit SHA.
MODEL_PINS: dict[tuple[str, str], str] = {
    ("turboderp/qwen3-8b-exl3", "4.0bpw"): "1fd66d10f8fbdf071a0ff35842a2d1bf0df94b45",
    ("turboderp/qwen3-8b-exl3", "1fd66d10f8fbdf071a0ff35842a2d1bf0df94b45"): "1fd66d10f8fbdf071a0ff35842a2d1bf0df94b45",
    ("turboderp/qwen3.5-9b-exl3", "4.00bpw"): "01192d8c6d9cbd94f9cf99c0ddb85e9e217ccc01",
    ("turboderp/qwen3.5-9b-exl3", "4.0bpw"): "01192d8c6d9cbd94f9cf99c0ddb85e9e217ccc01",
    ("turboderp/qwen3.5-9b-exl3", "01192d8c6d9cbd94f9cf99c0ddb85e9e217ccc01"): "01192d8c6d9cbd94f9cf99c0ddb85e9e217ccc01",
    ("turboderp/qwen3.8-27b-exl3", "4.00bpw"): "113cf7ab958054860e43fb7f3063b1af19171095",
    ("turboderp/qwen3.8-27b-exl3", "4.0bpw"): "113cf7ab958054860e43fb7f3063b1af19171095",
    ("turboderp/qwen3.8-27b-exl3", "113cf7ab958054860e43fb7f3063b1af19171095"): "113cf7ab958054860e43fb7f3063b1af19171095",
    ("turboderp/llama-3.1-70b-instruct-exl3", "4.0bpw"): "25a8e5aa89d15d5882a196528a0673c9c160ead7",
    ("turboderp/llama-3.1-70b-instruct-exl3", "4.00bpw"): "25a8e5aa89d15d5882a196528a0673c9c160ead7",
    ("turboderp/llama-3.1-70b-instruct-exl3", "25a8e5aa89d15d5882a196528a0673c9c160ead7"): "25a8e5aa89d15d5882a196528a0673c9c160ead7",
}

LLAMA31_REPOS = {"turboderp/llama-3.1-70b-instruct-exl3"}
FLASH_NEXT_REPOS = {"turboderp/qwen3.8-flash-next-exl3"}

# turboderp EXL3 repos often ship an almost-empty `main` branch.
TURBODERP_EXL3_RE = re.compile(r"^turboderp/.+exl3", re.IGNORECASE)
HF_REPO_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*$")
SHA_RE = re.compile(r"^[0-9a-f]{7,40}$", re.IGNORECASE)
SAFE_DIR_RE = re.compile(r"[^A-Za-z0-9._-]+")

# These names must never be used as a revision for turboderp EXL3 quants.
EMPTY_MAIN_ALIASES = {"", "main", "origin/main", "refs/heads/main", "head"}


class ModelError(ValueError):
    """Raised when a requested model / revision cannot be used."""


def is_exl2_request(model_id: str, revision: str | None = None, extra: str | None = None) -> bool:
    blob = " ".join(p for p in (model_id, revision, extra) if p).lower()
    # Word-ish tokens so we do not trip on "exl3".
    return bool(re.search(r"(^|[^a-z0-9])exl2([^a-z0-9]|$)|exllamav2|exllama-v2|exllama2", blob))


def is_turboderp_exl3(model_id: str) -> bool:
    return bool(TURBODERP_EXL3_RE.match((model_id or "").strip()))


def is_empty_main_revision(revision: str | None) -> bool:
    return (revision or "").strip().lower() in EMPTY_MAIN_ALIASES


def resolve_revision(model_id: str, revision: str | None) -> str:
    """Map a branch alias (e.g. 4.0bpw) to a pinned SHA when we have one.

    Raises ModelError for EXL2 requests and for the empty `main` branch of
    turboderp EXL3 quants (those repos are almost empty on `main`).
    """
    model_id = (model_id or "").strip()
    revision = (revision or "").strip()
    if not model_id:
        raise ModelError("model_id is required")
    if not HF_REPO_RE.match(model_id):
        raise ModelError(f"model_id must be a Hugging Face repo id (org/name), got {model_id!r}")
    if is_exl2_request(model_id, revision):
        raise ModelError(
            "EXL2 is not supported on this worker. TabbyAPI main (ExLlamaV3) loads "
            "EXL3 and native FP16/BF16 only. Do not use the exl2-checkpoint branch."
        )
    if is_turboderp_exl3(model_id) and is_empty_main_revision(revision):
        hint = ""
        if model_id.lower() == DEFAULT_MODEL_ID.lower():
            hint = (
                f" For the default model use revision {DEFAULT_MODEL_REVISION_NAME!r} "
                f"or SHA {DEFAULT_MODEL_REVISION}."
            )
        raise ModelError(
            f"Refusing revision {revision or 'main'!r} for {model_id}: turboderp EXL3 "
            f"repos typically have an almost-empty `main` branch, so the download "
            f"would fail or yield no weights. Pass a bpw branch (for example 4.0bpw) "
            f"or a commit SHA.{hint}"
        )
    if not revision:
        # Non-turboderp models may still need an explicit revision, but we only
        # hard-fail the known-empty `main` case above.
        raise ModelError("revision is required (do not rely on a floating main branch)")

    pin = MODEL_PINS.get((model_id.lower(), revision.lower()))
    return pin or revision


def model_warnings(model_id: str) -> list[str]:
    warnings: list[str] = []
    low = model_id.lower()
    if low in LLAMA31_REPOS:
        warnings.append(
            f"{model_id} weights are licensed under the Llama 3.1 Community License, "
            "not Apache-2.0. This is an optional larger model, not the worker default."
        )
    if low in FLASH_NEXT_REPOS:
        warnings.append(
            f"{model_id} is not recommended in v1 (card license: other / qwen-community-1.0, "
            "very large weights). Prefer the default 8B or the 27B 4.00bpw option."
        )
    return warnings


def local_model_name(model_id: str, revision: str) -> str:
    """Folder name under model_dir (what TabbyAPI's model_name field expects)."""
    repo = SAFE_DIR_RE.sub("_", model_id.replace("/", "__"))
    rev = SAFE_DIR_RE.sub("_", revision)
    if SHA_RE.match(revision) and len(revision) >= 12:
        rev = revision[:12]
    return f"{repo}--{rev}"


def local_model_dir(model_id: str, revision: str, root: str | None = None) -> str:
    return os.path.join(root or models_root(), local_model_name(model_id, revision))


@dataclass
class WeightLocation:
    model_id: str
    revision: str
    path: str
    downloaded: bool


Downloader = Callable[..., str]


def ensure_weights(
    model_id: str,
    revision: str,
    token: str | None = None,
    progress: Callable[[dict], None] | None = None,
    downloader: Downloader | None = None,
    root: str | None = None,
) -> WeightLocation:
    """Download (or reuse) a pinned snapshot into the volume / ephemeral cache."""
    revision = resolve_revision(model_id, revision)
    dest = local_model_dir(model_id, revision, root=root)
    marker = os.path.join(dest, "config.json")
    if os.path.isfile(marker):
        return WeightLocation(model_id, revision, dest, downloaded=False)

    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if progress:
        progress({"stage": "downloading_weights", "model_id": model_id, "revision": revision})

    def _default_download(**kwargs) -> str:
        from huggingface_hub import snapshot_download

        return snapshot_download(**kwargs)

    fn = downloader or _default_download
    path = fn(
        repo_id=model_id,
        revision=revision,
        local_dir=dest,
        token=token,
    )
    if not os.path.isfile(os.path.join(path, "config.json")) and not os.path.isfile(marker):
        raise ModelError(
            f"snapshot for {model_id}@{revision} has no config.json; "
            "the revision is probably empty or is not an EXL3 model folder"
        )
    return WeightLocation(model_id, revision, path or dest, downloaded=True)
