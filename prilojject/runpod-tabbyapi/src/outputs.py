"""Job result helpers: OpenAI payload plus worker metadata, never secrets."""

from __future__ import annotations

import time
from typing import Any

from .secret_utils import redact

SECRETISH_RESULT_KEYS = {
    "api_key", "apikey", "api-key", "hf_token", "token", "authorization",
    "admin_key", "secret", "password", "access_token", "runpod_api_key",
}


def gpu_info() -> dict[str, Any]:
    info: dict[str, Any] = {"gpu": False}
    try:
        import torch

        if torch.cuda.is_available():
            idx = torch.cuda.current_device()
            props = torch.cuda.get_device_properties(idx)
            info = {
                "gpu": True,
                "name": props.name,
                "total_memory_gb": round(props.total_memory / (1024 ** 3), 2),
                "index": idx,
                "cuda": getattr(torch.version, "cuda", None),
            }
            return info
    except Exception:
        pass
    try:
        import subprocess

        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"],
            text=True,
            timeout=5,
        ).strip()
        if out:
            name, mem = [p.strip() for p in out.splitlines()[0].split(",", 1)]
            info = {"gpu": True, "name": name, "memory": mem}
    except Exception:
        pass
    return info


def strip_secrets(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {
            k: strip_secrets(v)
            for k, v in obj.items()
            if str(k).strip().lower() not in SECRETISH_RESULT_KEYS
        }
    if isinstance(obj, list):
        return [strip_secrets(v) for v in obj]
    if isinstance(obj, str):
        return redact(obj)
    return obj


def _message(openai_body: dict[str, Any]) -> dict[str, Any]:
    choices = openai_body.get("choices") or []
    if not choices:
        return {}
    ch0 = choices[0] or {}
    msg = ch0.get("message") or {}
    return msg if isinstance(msg, dict) else {}


def choice_text(openai_body: dict[str, Any]) -> str:
    msg = _message(openai_body)
    if msg.get("content"):
        return str(msg["content"])
    choices = openai_body.get("choices") or []
    if not choices:
        return ""
    return str((choices[0] or {}).get("text") or "")


def choice_reasoning(openai_body: dict[str, Any]) -> str:
    msg = _message(openai_body)
    for key in ("reasoning_content", "reasoning", "thinking"):
        if msg.get(key):
            return str(msg[key])
    return ""


def build_result(
    *,
    openai_body: dict[str, Any] | None,
    config: dict[str, Any],
    worker_version: str,
    gpu: dict[str, Any] | None,
    started: float,
    warnings: list[str],
    error: str | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    elapsed = round(time.time() - started, 2)
    result: dict[str, Any] = {
        "status": "error" if error else "completed",
        "worker_version": worker_version,
        "gpu": gpu or {},
        "config": strip_secrets(config),
        "elapsed_seconds": elapsed,
        "warnings": list(warnings),
        "refresh_worker": False,
    }
    if openai_body:
        clean = strip_secrets(openai_body)
        # Promote the OpenAI-compatible fields to the top level.
        for key in ("id", "object", "created", "model", "choices", "usage", "system_fingerprint"):
            if key in clean:
                result[key] = clean[key]
        result["openai"] = clean
    if extra:
        result.update(strip_secrets(extra))
    if error:
        result["error"] = redact(error)
        result["status"] = "error"
    return result
