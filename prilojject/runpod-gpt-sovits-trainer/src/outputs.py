"""Deliver trained GPT + SoVITS weights: HF Hub, S3-compatible bucket, presigned PUT; optional sample."""

from __future__ import annotations

import base64
import logging
import os
from typing import Any

import requests

from .secret_utils import redact

log = logging.getLogger(__name__)

BUCKET_ENV = ("BUCKET_ENDPOINT_URL", "BUCKET_ACCESS_KEY_ID", "BUCKET_SECRET_ACCESS_KEY")
MAX_BASE64_BYTES = 20 * 2**20  # 20 MiB cap for a short sample wav
UPSTREAM_SHA = "6d51ffceafbf240145619af4c92408a6e54b7924"


def bucket_configured() -> bool:
    return all(os.environ.get(k) for k in BUCKET_ENV)


def encode_file_base64(path: str, max_bytes: int = MAX_BASE64_BYTES) -> str | None:
    size = os.path.getsize(path)
    if size > max_bytes:
        return None
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode()


def model_card(cfg, output_name: str, train: dict[str, Any], dataset: dict[str, Any]) -> str:
    version = cfg.version
    lines = [
        "---",
        "tags:",
        "- gpt-sovits",
        "- text-to-speech",
        "- voice-cloning",
        "- runpod",
        f"- {version}",
        "---",
        "",
        f"# {output_name}",
        "",
        f"Few-shot **GPT-SoVITS {version}** voice trained with "
        f"[RVC-Boss/GPT-SoVITS](https://github.com/RVC-Boss/GPT-SoVITS) "
        f"(`{UPSTREAM_SHA}`) on Runpod Serverless using "
        "[prilojject/runpod-gpt-sovits-trainer](https://github.com/prilojject/runpod-gpt-sovits-trainer).",
        "",
        f"- version: `{version}`",
        f"- language (dataset): `{cfg.language}`",
        f"- speaker_name: `{cfg.speaker_name}`",
        f"- train_stages: `{cfg.train_stages}`",
        f"- SoVITS epochs: {cfg.sovits_epochs}" + (" (LoRA)" if cfg.is_lora_sovits else " (full fine-tune)"),
        f"- GPT epochs: {cfg.gpt_epochs}",
        f"- seed: {cfg.seed}",
        f"- clips: {dataset.get('clips_used')}, audio: {dataset.get('total_seconds')}s",
        "",
        "## How to load the weights",
        "",
        "In the official GPT-SoVITS WebUI, pick this version and load:",
        "",
        f"- SoVITS: the `.pth` file (folder `SoVITS_weights_{version}/` in the official layout)",
        f"- GPT: the `.ckpt` file (folder `GPT_weights_{version}/`)",
        "",
        "Or with the official CLI (from the GPT-SoVITS repo root):",
        "",
        "```bash",
        "python -s GPT_SoVITS/inference_cli.py \\",
        "  --gpt_model /path/to/{name}.ckpt \\".format(name=output_name),
        "  --sovits_model /path/to/{name}.pth \\".format(name=output_name),
        "  --ref_audio ref.wav --ref_text ref.txt --ref_language 英文 \\",
        "  --target_text target.txt --target_language 英文 \\",
        "  --output_path ./out",
        "```",
        "",
        "Use a short clean clip of the same speaker as the reference audio, plus its transcript.",
        "",
        "This worker is MIT licensed. GPT-SoVITS is MIT, © 2024 RVC-Boss.",
        "",
    ]
    return "\n".join(lines)


def push_to_hf(cfg, token: str, files: list[str], card: str) -> str:
    from huggingface_hub import CommitOperationAdd, HfApi
    api = HfApi(token=token)
    api.create_repo(repo_id=cfg.hf_repo_id, repo_type="model", private=cfg.hf_private, exist_ok=True)
    ops = [CommitOperationAdd(path_in_repo="README.md", path_or_fileobj=card.encode())]
    for path in files:
        ops.append(CommitOperationAdd(path_in_repo=os.path.basename(path), path_or_fileobj=path))
    api.create_commit(
        repo_id=cfg.hf_repo_id, repo_type="model", operations=ops,
        commit_message=f"GPT-SoVITS {cfg.version} {cfg.speaker_name} "
                       f"(SoVITS {cfg.sovits_epochs} ep, GPT {cfg.gpt_epochs} ep)",
    )
    return f"https://huggingface.co/{cfg.hf_repo_id}"


def upload_bucket(path: str, prefix: str) -> str:
    from runpod.serverless.utils.rp_upload import upload_file_to_bucket
    return upload_file_to_bucket(file_name=os.path.basename(path), file_location=path,
                                 bucket_name=os.environ.get("BUCKET_NAME") or None, prefix=prefix)


def put_presigned(url: str, path: str) -> int:
    with open(path, "rb") as f:
        r = requests.put(url, data=f, headers={"Content-Type": "application/octet-stream"}, timeout=(15, 900))
    if r.status_code >= 300:
        raise RuntimeError(f"presigned PUT returned HTTP {r.status_code}: {r.text[:200]}")
    return r.status_code


def deliver(cfg, run_name: str, output_name: str, sovits_path: str | None, gpt_path: str | None,
            sample_path: str | None, train: dict[str, Any], dataset: dict[str, Any],
            token: str | None, persistent: bool) -> tuple[dict[str, Any], list[str]]:
    out: dict[str, Any] = {"persistent_storage": persistent}
    warnings: list[str] = []
    files: list[str] = []
    if sovits_path:
        out["sovits_file"] = os.path.basename(sovits_path)
        out["sovits_path"] = sovits_path
        out["sovits_size_mb"] = round(os.path.getsize(sovits_path) / 2**20, 2)
        files.append(sovits_path)
        if persistent:
            out["sovits_volume_path"] = sovits_path
    if gpt_path:
        out["gpt_file"] = os.path.basename(gpt_path)
        out["gpt_path"] = gpt_path
        out["gpt_size_mb"] = round(os.path.getsize(gpt_path) / 2**20, 2)
        files.append(gpt_path)
        if persistent:
            out["gpt_volume_path"] = gpt_path
    if sample_path and os.path.isfile(sample_path):
        out["sample_file"] = os.path.basename(sample_path)
        out["sample_path"] = sample_path
        files.append(sample_path)

    delivered = persistent and bool(files)
    card = model_card(cfg, output_name, train, dataset)
    card_dir = os.path.dirname(sovits_path or gpt_path or ".")
    with open(os.path.join(card_dir, "README.md"), "w", encoding="utf-8") as f:
        f.write(card)

    if cfg.hf_repo_id and token and files:
        try:
            out["hf_repo_url"] = push_to_hf(cfg, token, files, card)
            delivered = True
        except Exception as exc:
            out["hf_error"] = redact(str(exc)).splitlines()[0][:400]
            log.error("HF upload failed: %s", out["hf_error"])
    if cfg.upload_url and sovits_path:
        try:
            out["upload_url_status"] = put_presigned(cfg.upload_url, sovits_path)
            delivered = True
        except Exception as exc:
            out["upload_url_error"] = redact(str(exc))[:400].replace(cfg.upload_url, "<presigned url>")
    if cfg.upload_to_bucket and bucket_configured() and files:
        try:
            prefix = f"gpt-sovits/{run_name}"
            for path in files:
                key = "bucket_sovits_url" if path.endswith(".pth") else (
                    "bucket_gpt_url" if path.endswith(".ckpt") else "bucket_sample_url"
                )
                out[key] = upload_bucket(path, prefix)
            delivered = True
        except Exception as exc:
            out["bucket_error"] = redact(str(exc))[:400]
    if not delivered:
        warnings.append(
            "the weights were not delivered anywhere persistent: attach a network volume, or set "
            "hf_repo_id (+HF_TOKEN), upload_url, or BUCKET_* env vars. They are lost when the worker stops."
        )
    return out, warnings
