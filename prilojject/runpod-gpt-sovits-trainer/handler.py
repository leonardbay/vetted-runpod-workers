"""Runpod Serverless entry point: headless GPT-SoVITS few-shot voice training.

Local dry run (no GPU, no model weights):
    python handler.py --test_input '{"input": {"dry_run": true, "dataset_url": "https://.../data.zip"}}'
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
from src.dataset import DatasetError, prepare_dataset  # noqa: E402
from src.paths import GSV_DIR, configure_caches, has_volume, model_cache_dir, output_root  # noqa: E402
from src.secret_utils import RedactFilter, get_hf_token, redact  # noqa: E402

configure_caches()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
for h in logging.getLogger().handlers:
    h.addFilter(RedactFilter())
log = logging.getLogger("gpt-sovits-worker")

# Official default: fp16 on GPU (is_half=True). Do not force bf16.
IS_HALF = True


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
    # Always start the next job on a fresh worker (frees GPU memory, drops partial downloads).
    result["refresh_worker"] = True
    return result


def _handle(job: dict) -> dict[str, Any]:
    started = time.time()
    try:
        cfg = resolve_config(job.get("input") or {})
    except ConfigError as exc:
        return {"error": f"invalid input: {exc}"}

    run_name = cfg.run_name or str(job.get("id") or f"run-{int(started)}")
    output_name = cfg.output_name or f"{cfg.speaker_name}_{cfg.version}"
    token = get_hf_token()
    progress = _progress_fn(job)
    persistent = has_volume()
    run_dir = os.path.join(output_root(), run_name)
    work = os.path.join("/tmp/gpt-sovits/work", run_name)
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work, exist_ok=True)

    result: dict[str, Any] = {
        "worker_version": __version__,
        "run_name": run_name,
        "version": cfg.version,
        "config": cfg.public_dict(),
        "warnings": list(cfg.warnings),
    }
    if not persistent:
        result["warnings"].append(
            "no network volume: pretrained weights are re-downloaded on every cold start "
            "(attach one to cache them under /runpod-volume/gpt-sovits/models)"
        )

    try:
        progress({"stage": "preparing_dataset"})
        report = prepare_dataset(cfg, work)
    except DatasetError as exc:
        return {"error": f"dataset: {exc}", **{k: result[k] for k in ("run_name", "config")}}
    except Exception as exc:
        log.error("dataset failed: %s", redact(traceback.format_exc()))
        return {"error": f"dataset failed: {redact(str(exc)).splitlines()[0][:400]}"}
    result["dataset"] = report.as_dict()
    result["warnings"] += report.warnings

    if cfg.dry_run:
        from src.models import check_access
        access = check_access(cfg, token)
        result.update({
            "dry_run": True,
            "status": "ok" if all(v.get("ok") for v in access.values()) else "error",
            "model_access": access,
            "model_download_gb": round(sum(v.get("size_gb") or 0 for v in access.values() if v.get("ok")), 2),
            "elapsed_seconds": round(time.time() - started, 2),
        })
        if result["status"] == "error":
            result["error"] = "pretrained files not reachable: " + "; ".join(
                f"{k}: {v.get('error')}" for k, v in access.items() if not v.get("ok"))
        shutil.rmtree(work, ignore_errors=True)
        return result

    from src.models import ModelError, ensure_models
    from src.train import (
        TrainingError, copy_weights, find_gpt_weight, find_sovits_weight, gpu_info,
        maybe_infer_sample, official_batch_size, prepare_features, run_command,
        s1_train_command, s2_train_command, write_s1_config, write_s2_config,
    )
    from src.models import gpt_pretrained_rel, sovits_pretrained_rel

    gpu = gpu_info()
    result["gpu"] = gpu
    if not gpu["gpu"]:
        return {"error": "no CUDA GPU visible to the worker", **{k: result[k] for k in ("run_name", "config")}}
    if gpu.get("supported") is False:
        return {"error": f"GPU {gpu['gpu']} (compute {gpu.get('compute_capability')}) is not supported by this "
                         "image's PyTorch/CUDA build (Blackwell MIG GPUs are excluded in hub.json); "
                         "redeploy on Ampere/Ada (RTX 4090, L40S, A6000 Ada, A6000, A40)",
                **{k: result[k] for k in ("run_name", "config")}, "gpu": gpu}

    try:
        _paths, minfo = ensure_models(cfg, token, progress)
    except ModelError as exc:
        return {"error": str(exc), **{k: result[k] for k in ("run_name", "config")}}
    result["models"] = minfo

    os.makedirs(run_dir, exist_ok=True)
    cache = model_cache_dir()
    exp_name = run_name
    exp_dir = os.path.join(GSV_DIR, "logs", exp_name)
    shutil.rmtree(exp_dir, ignore_errors=True)
    os.makedirs(exp_dir, exist_ok=True)
    log_path = os.path.join(run_dir, "train.log")
    timeout_s = int(os.environ.get("TRAIN_TIMEOUT_SECONDS", "0")) or None
    batch = official_batch_size(cfg.version, gpu["vram_gb"], report.clips_used, cfg.batch_size)
    result["batch_size"] = batch

    training: dict[str, Any] = {
        "stages": cfg.train_stages,
        "sovits_epochs": cfg.sovits_epochs,
        "gpt_epochs": cfg.gpt_epochs,
        "batch_size": batch,
        "is_half": IS_HALF,
    }

    try:
        progress({"stage": "prepare_features"})
        training["prepare"] = prepare_features(
            cfg, inp_text=report.list_path, inp_wav_dir=report.wavs_dir,
            exp_name=exp_name, exp_dir=exp_dir, is_half=IS_HALF,
            log_path=log_path, progress=progress, timeout_s=timeout_s,
        )

        if cfg.train_stages in ("both", "sovits"):
            s2_cfg = os.path.join(work, "tmp_s2.json")
            write_s2_config(
                cfg, exp_name=exp_name, exp_dir=exp_dir, tmp_path=s2_cfg, batch_size=batch,
                pretrained_s2g=os.path.join(cache, sovits_pretrained_rel(cfg.version)),
                pretrained_s2d=os.path.join(cache, sovits_pretrained_rel(cfg.version).replace("s2G", "s2D")),
                is_half=IS_HALF,
            )
            shutil.copy2(s2_cfg, os.path.join(run_dir, "tmp_s2.json"))
            progress({"stage": "train_sovits"})
            training["sovits"] = run_command(
                s2_train_command(s2_cfg, cfg.version), log_path, progress, "train_sovits",
                total_steps=cfg.sovits_epochs, timeout_s=timeout_s,
            )

        if cfg.train_stages in ("both", "gpt"):
            s1_cfg = os.path.join(work, "tmp_s1.yaml")
            write_s1_config(
                cfg, exp_name=exp_name, exp_dir=exp_dir, tmp_path=s1_cfg, batch_size=batch,
                pretrained_s1=os.path.join(cache, gpt_pretrained_rel(cfg.version)),
                is_half=IS_HALF,
            )
            shutil.copy2(s1_cfg, os.path.join(run_dir, "tmp_s1.yaml"))
            progress({"stage": "train_gpt"})
            training["gpt"] = run_command(
                s1_train_command(s1_cfg), log_path, progress, "train_gpt",
                total_steps=cfg.gpt_epochs, timeout_s=timeout_s,
                extra_env={"_CUDA_VISIBLE_DEVICES": "0", "hz": "25hz"},
            )
    except TrainingError as exc:
        return {"error": redact(str(exc))[:4000], "run_name": run_name, "gpu": gpu,
                "training": training, "log_path": log_path}
    except Exception as exc:
        log.error("training crashed: %s", redact(traceback.format_exc()))
        return {"error": f"training crashed: {redact(str(exc)).splitlines()[0][:500]}", "run_name": run_name}

    result["training"] = training
    sovits_src = find_sovits_weight(cfg.version, exp_name) if cfg.train_stages in ("both", "sovits") else None
    gpt_src = find_gpt_weight(cfg.version, exp_name) if cfg.train_stages in ("both", "gpt") else None
    if cfg.train_stages in ("both", "sovits") and not sovits_src:
        return {"error": "SoVITS training finished but no .pth was written to SoVITS_weights_*",
                "run_name": run_name, "training": training, "log_path": log_path}
    if cfg.train_stages in ("both", "gpt") and not gpt_src:
        return {"error": "GPT training finished but no .ckpt was written to GPT_weights_*",
                "run_name": run_name, "training": training, "log_path": log_path}

    copied = copy_weights(sovits_src, gpt_src, run_dir, output_name)
    sovits_path = copied.get("sovits")
    gpt_path = copied.get("gpt")

    sample_path = None
    if cfg.num_samples > 0 and sovits_path and gpt_path:
        try:
            # Use the first training clip + its caption as the official reference.
            first = report.example_lines[0] if report.example_lines else ""
            ref_text = first.split("|", 3)[-1] if first else "Hello."
            ref_wav = os.path.join(report.wavs_dir, first.split("|", 1)[0]) if first else ""
            sample_path = maybe_infer_sample(
                cfg, gpt_path=gpt_path, sovits_path=sovits_path,
                ref_wav=ref_wav, ref_text=ref_text,
                out_dir=os.path.join(run_dir, "samples"),
                log_path=log_path, progress=progress, timeout_s=timeout_s,
            )
            if sample_path:
                shutil.copy2(sample_path, os.path.join(run_dir, "sample.wav"))
                sample_path = os.path.join(run_dir, "sample.wav")
        except Exception as exc:
            result["warnings"].append(f"sample inference failed: {redact(str(exc)).splitlines()[0][:240]}")

    from src.outputs import deliver, encode_file_base64
    progress({"stage": "uploading"})
    artifacts, warns = deliver(
        cfg, run_name, output_name, sovits_path, gpt_path, sample_path,
        training, report.as_dict(), token, persistent,
    )
    result["warnings"] += warns
    if cfg.return_sample_base64 and sample_path:
        b64 = encode_file_base64(sample_path)
        if b64:
            artifacts["sample_base64"] = b64
        else:
            result["warnings"].append("return_sample_base64 skipped: sample is larger than 20 MiB")
    result["artifacts"] = artifacts
    result.update({"status": "completed", "elapsed_seconds": round(time.time() - started, 1)})
    shutil.rmtree(work, ignore_errors=True)
    return result


if __name__ == "__main__":
    import runpod

    runpod.serverless.start({"handler": handler})
