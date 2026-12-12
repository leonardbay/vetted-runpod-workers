"""Runpod Serverless entry point: headless Qwen3-VL OpenAI-compatible API.

Documents / OCR / VQA / screenshots via vLLM chat.completions.
Batch zip/list inputs return a JSON manifest per file.

This is not prilojject/runpod-qwen-vl-caption (no LoRA sidecar .txt) and
not a generic worker-vllm. Gradio and DashScope are never started.

Local dry run (no GPU, no model weights download beyond a Hub HEAD):
    python handler.py --test_input '{"input": {"dry_run": true, "image_url": "https://.../page.png", "task": "ocr"}}'
"""

from __future__ import annotations

import logging
import os
import shutil
import sys
import time
import traceback
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src import __version__
from src.config import ConfigError, resolve_config
from src.media import (
    MediaError,
    materialize_single_urls,
    prepare_batch,
)
from src.messages import build_inference_messages, collect_message_image_urls
from src.paths import configure_caches, has_volume, output_root
from src.secret_utils import RedactFilter, get_hf_token, redact

configure_caches()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
for h in logging.getLogger().handlers:
    h.addFilter(RedactFilter())
log = logging.getLogger("qwen3-vl-api-worker")


def _progress_fn(job: dict):
    def send(payload: dict) -> None:
        log.info("progress: %s", payload)
        if job.get("id") and not str(job["id"]).startswith("local") and os.environ.get("RUNPOD_POD_ID"):
            try:
                import runpod
                runpod.serverless.progress_update(job, payload)
            except Exception as exc:  # best effort
                log.debug("progress_update failed: %s", exc)
    return send


def handler(job: dict) -> dict[str, Any]:
    result = _handle(job)
    # Keep the ~8.3 GiB 4B model / vLLM engine in worker memory across jobs.
    # Do not copy refresh_worker=true from the trainer listings.
    result["refresh_worker"] = False
    return result


def _envelope(cfg, run_name: str, started: float, **extra: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "worker_version": __version__,
        "run_name": run_name,
        "status": extra.pop("status", "error"),
        "config": cfg.public_dict() if cfg is not None else {},
        "warnings": list(getattr(cfg, "warnings", []) if cfg is not None else []),
    }
    body.update(extra)
    if "elapsed_seconds" not in body:
        body["elapsed_seconds"] = round(time.time() - started, 2)
    return body


def _collect_helper_urls(cfg) -> list[str]:
    urls: list[str] = []
    if cfg.image_url:
        urls.append(cfg.image_url)
    urls.extend(cfg.image_urls)
    return urls


def _handle(job: dict) -> dict[str, Any]:
    started = time.time()
    try:
        cfg = resolve_config(job.get("input") or {})
    except ConfigError as exc:
        return {"error": f"invalid input: {exc}", "refresh_worker": False}

    run_name = cfg.run_name or str(job.get("id") or f"run-{int(started)}")
    cfg.values["run_name"] = run_name
    token = get_hf_token()
    progress = _progress_fn(job)
    persistent = has_volume()
    run_dir = os.path.join(output_root(), run_name)
    work = os.path.join("/tmp/qwen3-vl-api/work", run_name)
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work, exist_ok=True)
    os.makedirs(run_dir, exist_ok=True)

    warnings = list(cfg.warnings)
    if not persistent:
        warnings.append(
            "no network volume: Qwen3-VL-4B-Instruct weights (~8.27 GiB) are re-downloaded "
            "on every cold start (attach one to cache them under /runpod-volume/qwen3-vl-api/models)"
        )

    try:
        progress({"stage": "preparing_media"})
        items = []
        media_report = None
        if cfg.is_batch:
            media_report = prepare_batch(cfg.dataset_url, work)
            items = media_report.items
            warnings += media_report.warnings
        else:
            urls = _collect_helper_urls(cfg)
            if cfg.messages:
                urls = collect_message_image_urls(cfg.messages) + urls
            if urls:
                media_report = materialize_single_urls(urls, work, source_label="request")
                items = media_report.items
                warnings += media_report.warnings
            elif cfg.video_url and not cfg.dry_run:
                # Should-path: pass the video URL through to vLLM without a local download.
                items = []
    except MediaError as exc:
        shutil.rmtree(work, ignore_errors=True)
        return _envelope(cfg, run_name, started, status="error", error=f"media: {exc}", warnings=warnings)
    except Exception as exc:
        log.error("media failed: %s", redact(traceback.format_exc()))
        shutil.rmtree(work, ignore_errors=True)
        return _envelope(
            cfg, run_name, started, status="error",
            error=f"media failed: {redact(str(exc)).splitlines()[0][:400]}",
            warnings=warnings,
        )

    if cfg.dry_run:
        from src.models import check_access
        access = check_access(cfg, token)
        result = _envelope(
            cfg, run_name, started,
            status="ok" if access.get("ok") else "error",
            dry_run=True,
            model_access=access,
            prompt=cfg.prompt_text,
            images=len(items),
            warnings=warnings,
        )
        if media_report is not None:
            result["dataset"] = media_report.as_dict()
        if result["status"] == "error":
            result["error"] = "weights not reachable: " + str(access.get("error"))
        shutil.rmtree(work, ignore_errors=True)
        return result

    from src.inference import InferenceError, get_engine, gpu_info, sampling_from_config
    from src.models import ModelError, ensure_models

    gpu = gpu_info()
    if not gpu.get("gpu"):
        shutil.rmtree(work, ignore_errors=True)
        return _envelope(cfg, run_name, started, status="error", error="no CUDA GPU visible to the worker", gpu=gpu, warnings=warnings)

    try:
        model_path = ensure_models(cfg, token, progress)
        engine = get_engine(cfg, model_path, progress)
    except (ModelError, InferenceError) as exc:
        shutil.rmtree(work, ignore_errors=True)
        return _envelope(cfg, run_name, started, status="error", error=str(exc), gpu=gpu, warnings=warnings)

    sampling = sampling_from_config(cfg)

    # Batch: one completion per file. Single / chat: one completion for all images.
    if cfg.is_batch:
        results: list[dict[str, Any]] = []
        failed = 0
        for item in items:
            progress({"stage": "inference", "file": item.name})
            try:
                messages = build_inference_messages(cfg, [item])
                completion = engine.chat(messages, sampling)
                text = ((completion.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
                if not str(text).strip():
                    failed += 1
                    warnings.append(f"{item.name}: empty model response")
                results.append({
                    "file": item.name,
                    "text": text,
                    "usage": completion.get("usage"),
                    "model": completion.get("model") or cfg.model_id,
                    "finish_reason": ((completion.get("choices") or [{}])[0].get("finish_reason")),
                })
            except Exception as exc:
                failed += 1
                log.error("inference failed for %s: %s", item.name, redact(traceback.format_exc()))
                results.append({
                    "file": item.name,
                    "text": "",
                    "error": redact(str(exc)).splitlines()[0][:400],
                })

        from src.outputs import deliver, write_results_json
        manifest = {
            "model": cfg.model_id,
            "revision": cfg.model_revision,
            "dtype": "bfloat16",
            "task": cfg.task,
            "prompt": cfg.prompt_text,
            "max_model_len": cfg.max_model_len,
            "max_pixels": cfg.max_pixels,
            "min_pixels": cfg.min_pixels,
            "results": results,
        }
        json_path = os.path.join(run_dir, "results.json")
        write_results_json(json_path, manifest)
        progress({"stage": "uploading"})
        artifacts, deliver_warns = deliver(cfg, run_name, run_dir, json_path, token, persistent)
        warnings += deliver_warns
        status = "completed" if failed == 0 else "error"
        result = _envelope(
            cfg, run_name, started,
            status=status,
            gpu=gpu,
            results=results,
            artifacts=artifacts,
            warnings=warnings,
            elapsed_seconds=round(time.time() - started, 1),
        )
        if media_report is not None:
            result["dataset"] = media_report.as_dict()
        if failed and "error" not in result:
            result["error"] = f"inference failed or returned empty text for {failed} file(s)"
        shutil.rmtree(work, ignore_errors=True)
        return result

    # Single request (OpenAI messages or helper image_url / question).
    if not items and cfg.video_url:
        # Pass the official video_url through; vLLM fetches it.
        messages = cfg.messages or [{
            "role": "user",
            "content": [
                {"type": "video_url", "video_url": {"url": cfg.video_url}},
                {"type": "text", "text": cfg.prompt_text or "Describe this video."},
            ],
        }]
    else:
        messages = build_inference_messages(cfg, items)

    try:
        progress({"stage": "inference"})
        completion = engine.chat(messages, sampling)
    except Exception as exc:
        log.error("inference crashed: %s", redact(traceback.format_exc()))
        shutil.rmtree(work, ignore_errors=True)
        return _envelope(
            cfg, run_name, started, status="error",
            error=f"inference crashed: {redact(str(exc)).splitlines()[0][:500]}",
            gpu=gpu, warnings=warnings,
        )

    # OpenAI-compatible body at the top level, plus worker metadata.
    text = ((completion.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
    if not str(text).strip():
        warnings.append("model returned an empty completion")
    result = dict(completion)
    result.update({
        "worker_version": __version__,
        "run_name": run_name,
        "status": "completed" if str(text).strip() else "error",
        "config": cfg.public_dict(),
        "gpu": gpu,
        "warnings": warnings,
        "elapsed_seconds": round(time.time() - started, 1),
    })
    # Always report the actual model id, never a made-up one.
    result["model"] = completion.get("model") or cfg.model_id
    if result["status"] == "error":
        result["error"] = "model returned an empty completion"
    shutil.rmtree(work, ignore_errors=True)
    return result


if __name__ == "__main__":
    import runpod

    runpod.serverless.start({"handler": handler})
