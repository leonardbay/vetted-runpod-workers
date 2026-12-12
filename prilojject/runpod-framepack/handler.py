"""Runpod Serverless entry point: headless FramePack-F1 image-to-video.

Gradio is never started. The handler wraps official worker() from
demo_gradio_f1.py (and optionally demo_gradio.py for variant=original).

Local dry run (no GPU, no ~40 GiB weights):
    python handler.py --test_input '{"input": {"dry_run": true, "image_url": "https://example.com/a.jpg"}}'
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

from src import __version__  # noqa: E402
from src.config import ConfigError, resolve_config  # noqa: E402
from src.paths import USEFUL_WEIGHTS_GIB, configure_caches, has_volume, output_root  # noqa: E402
from src.secret_utils import RedactFilter, get_hf_token, redact  # noqa: E402

configure_caches()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
for h in logging.getLogger().handlers:
    h.addFilter(RedactFilter())
log = logging.getLogger("framepack-worker")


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
    # Keep the ~40 GiB stack in worker memory across jobs. Inference listing:
    # do not copy refresh_worker=true from trainer templates.
    result["refresh_worker"] = False
    return result


def _handle(job: dict) -> dict[str, Any]:
    started = time.time()
    try:
        cfg = resolve_config(job.get("input") or {})
    except ConfigError as exc:
        return {"error": f"invalid input: {exc}"}

    run_name = cfg.run_name or str(job.get("id") or f"run-{int(started)}")
    cfg.values["run_name"] = run_name
    token = get_hf_token()
    progress = _progress_fn(job)
    persistent = has_volume()
    run_dir = os.path.join(output_root(), run_name)
    work = os.path.join("/tmp/framepack/work", run_name)
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work, exist_ok=True)
    os.makedirs(run_dir, exist_ok=True)

    result: dict[str, Any] = {
        "worker_version": __version__,
        "run_name": run_name,
        "status": "error",
        "config": cfg.public_dict(),
        "warnings": list(cfg.warnings),
    }
    if not persistent:
        result["warnings"].append(
            f"no network volume: FramePack weights (~{USEFUL_WEIGHTS_GIB} GiB) are re-downloaded "
            "on every cold start (attach one to cache them under /runpod-volume/framepack/models). "
            "containerDiskInGb should be at least 80."
        )

    from src.image_input import ImageInputError, prepare_image

    try:
        progress({"stage": "preparing_image"})
        image_np, report = prepare_image(cfg, work)
    except ImageInputError as exc:
        return {"error": f"image: {exc}", **{k: result[k] for k in ("run_name", "config", "warnings")}}
    except Exception as exc:
        log.error("image prepare failed: %s", redact(traceback.format_exc()))
        return {"error": f"image prepare failed: {redact(str(exc)).splitlines()[0][:400]}"}

    result["image"] = report.as_dict()
    result["warnings"] += report.warnings

    if cfg.dry_run:
        from src.models import check_access

        access = check_access(cfg, token)
        result.update({
            "dry_run": True,
            "status": "ok" if access.get("ok") else "error",
            "model_access": access,
            "elapsed_seconds": round(time.time() - started, 2),
        })
        if result["status"] == "error":
            result["error"] = "weights not reachable: " + str(access.get("error"))
        shutil.rmtree(work, ignore_errors=True)
        return result

    from src.generate import GenerateError, generate_video, gpu_info
    from src.models import ModelError, load_models
    from src.outputs import deliver

    gpu = gpu_info()
    result["gpu"] = gpu
    if not gpu.get("gpu"):
        return {"error": "no CUDA GPU visible to the worker", **{k: result[k] for k in ("run_name", "config", "warnings")}}

    try:
        models = load_models(cfg, token, progress)
        result["config"]["high_vram"] = models.high_vram
        result["config"]["free_mem_gb"] = round(models.free_mem_gb, 2)
    except ModelError as exc:
        return {"error": str(exc), **{k: result[k] for k in ("run_name", "config", "gpu", "warnings")}}
    except Exception as exc:
        log.error("model load failed: %s", redact(traceback.format_exc()))
        return {"error": f"model load failed: {redact(str(exc)).splitlines()[0][:400]}"}

    mp4_path = os.path.join(run_dir, f"{run_name}.mp4")
    try:
        progress({"stage": "generating"})
        generate_video(cfg, image_np, mp4_path, models, progress)
    except GenerateError as exc:
        return {
            "error": f"generation failed: {exc}",
            "run_name": run_name,
            "gpu": gpu,
            "config": result["config"],
            "warnings": result["warnings"],
        }
    except Exception as exc:
        log.error("generation crashed: %s", redact(traceback.format_exc()))
        return {
            "error": f"generation crashed: {redact(str(exc)).splitlines()[0][:500]}",
            "run_name": run_name,
            "gpu": gpu,
        }

    progress({"stage": "uploading"})
    artifacts, warns = deliver(cfg, run_name, run_dir, mp4_path, token, persistent)
    result["warnings"] += warns
    result["artifacts"] = artifacts
    result.update({
        "status": "completed",
        "elapsed_seconds": round(time.time() - started, 1),
    })
    shutil.rmtree(work, ignore_errors=True)
    return result


if __name__ == "__main__":
    import runpod

    runpod.serverless.start({"handler": handler})
