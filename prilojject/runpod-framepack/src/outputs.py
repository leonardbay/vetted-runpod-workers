"""Deliver the MP4: volume path, Hugging Face, BUCKET_*, or presigned PUT."""

from __future__ import annotations

import base64
import logging
import os
import shutil
from typing import Any

import requests

from .media import probe_mp4
from .secret_utils import redact

log = logging.getLogger(__name__)

BUCKET_ENV = ("BUCKET_ENDPOINT_URL", "BUCKET_ACCESS_KEY_ID", "BUCKET_SECRET_ACCESS_KEY")
UPSTREAM_SHA = "97fe5dbe06ac1f337ece08935b1076a35eefeeb9"
MAX_INLINE_BYTES = 20 * 2**20  # 20 MiB cap on base64-in-response


def bucket_configured() -> bool:
    return all(os.environ.get(k) for k in BUCKET_ENV)


def push_to_hf(cfg, token: str, files: list[str], card: str) -> str:
    from huggingface_hub import CommitOperationAdd, HfApi

    api = HfApi(token=token)
    api.create_repo(repo_id=cfg.hf_repo_id, repo_type="model", private=cfg.hf_private, exist_ok=True)
    ops = [CommitOperationAdd(path_in_repo="README.md", path_or_fileobj=card.encode())]
    for path in files:
        ops.append(CommitOperationAdd(path_in_repo=os.path.basename(path), path_or_fileobj=path))
    api.create_commit(
        repo_id=cfg.hf_repo_id,
        repo_type="model",
        operations=ops,
        commit_message=f"FramePack {cfg.variant} video ({cfg.run_name or 'run'})",
    )
    return f"https://huggingface.co/{cfg.hf_repo_id}"


def upload_bucket(path: str, prefix: str) -> str:
    from runpod.serverless.utils.rp_upload import upload_file_to_bucket

    return upload_file_to_bucket(
        file_name=os.path.basename(path),
        file_location=path,
        bucket_name=os.environ.get("BUCKET_NAME") or None,
        prefix=prefix,
    )


def put_presigned(url: str, path: str) -> int:
    with open(path, "rb") as f:
        r = requests.put(url, data=f, headers={"Content-Type": "video/mp4"}, timeout=(15, 900))
    if r.status_code >= 300:
        raise RuntimeError(f"presigned PUT returned HTTP {r.status_code}: {r.text[:200]}")
    return r.status_code


def _card(cfg) -> str:
    return "\n".join([
        "---",
        "tags:",
        "- framepack",
        "- image-to-video",
        "- hunyuan-video",
        "- runpod",
        "---",
        "",
        "# FramePack video",
        "",
        "MP4 produced with [lllyasviel/FramePack](https://github.com/lllyasviel/FramePack) "
        f"(`{UPSTREAM_SHA}`) on Runpod Serverless using "
        "[prilojject/runpod-framepack](https://github.com/prilojject/runpod-framepack).",
        "",
        f"- variant: `{cfg.variant}`",
        f"- transformer: `{cfg.transformer_id()}` @ `{cfg.transformer_revision()}` (bfloat16)",
        f"- prompt: `{cfg.prompt}`",
        f"- seconds: {cfg.total_second_length}, steps: {cfg.steps}, tea_cache: {cfg.use_teacache}, seed: {cfg.seed}",
        "",
        "Upstream FramePack code is Apache-2.0. Video weights follow the Tencent Hunyuan "
        "Community License Agreement, Copyright © 2024 Tencent. All Rights Reserved. "
        "Powered by Tencent Hunyuan.",
        "",
    ])


def deliver(cfg, run_name: str, run_dir: str, mp4_path: str,
            token: str | None, persistent: bool) -> tuple[dict[str, Any], list[str]]:
    out: dict[str, Any] = {"persistent_storage": persistent}
    warnings: list[str] = []
    files: list[str] = []

    if mp4_path and os.path.isfile(mp4_path):
        dest = os.path.join(run_dir, os.path.basename(mp4_path))
        if os.path.realpath(mp4_path) != os.path.realpath(dest):
            shutil.copy2(mp4_path, dest)
            mp4_path = dest
        probe = probe_mp4(mp4_path)
        out.update({
            "mp4_file": os.path.basename(mp4_path),
            "mp4_path": mp4_path,
            "size_bytes": probe["size_bytes"],
            "size_mb": round(probe["size_bytes"] / 2**20, 3),
            "fps": probe.get("fps") or 30,
            "duration_seconds": probe.get("duration_seconds"),
            "frames": probe.get("frames"),
            "width": probe.get("width"),
            "height": probe.get("height"),
        })
        if persistent:
            out["mp4_volume_path"] = mp4_path
            out["volume_dir"] = run_dir
        files.append(mp4_path)
    else:
        warnings.append("no MP4 was produced")
        return out, warnings

    delivered = persistent and bool(files)
    card = _card(cfg)
    os.makedirs(run_dir, exist_ok=True)
    with open(os.path.join(run_dir, "README.md"), "w", encoding="utf-8") as f:
        f.write(card)

    if cfg.hf_repo_id and token and files:
        try:
            out["hf_repo_url"] = push_to_hf(cfg, token, files, card)
            delivered = True
        except Exception as exc:
            out["hf_error"] = redact(str(exc)).splitlines()[0][:400]
            log.error("HF upload failed: %s", out["hf_error"])
    if cfg.upload_url and files:
        try:
            out["upload_url_status"] = put_presigned(cfg.upload_url, files[0])
            delivered = True
        except Exception as exc:
            out["upload_url_error"] = redact(str(exc))[:400].replace(cfg.upload_url, "<presigned url>")
    if cfg.upload_to_bucket and bucket_configured() and files:
        try:
            out["bucket_mp4_url"] = upload_bucket(files[0], f"framepack/{run_name}")
            delivered = True
        except Exception as exc:
            out["bucket_error"] = redact(str(exc))[:400]

    if cfg.return_video_in_response and files:
        size = os.path.getsize(files[0])
        if size > MAX_INLINE_BYTES:
            warnings.append(
                f"MP4 is {round(size/2**20, 2)} MiB; skipping base64 in the response "
                f"(cap is {MAX_INLINE_BYTES // 2**20} MiB)"
            )
        else:
            with open(files[0], "rb") as f:
                out["video_base64"] = base64.b64encode(f.read()).decode("ascii")
            out["video_mime"] = "video/mp4"

    if not delivered:
        warnings.append(
            "the MP4 was not delivered anywhere persistent: attach a network volume, "
            "or set hf_repo_id (+HF_TOKEN), upload_url, or BUCKET_* env vars. "
            "The file is lost when the worker stops."
        )
    return out, warnings
