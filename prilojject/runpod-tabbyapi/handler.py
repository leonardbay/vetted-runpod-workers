"""Runpod Serverless entry point: headless TabbyAPI (ExLlamaV3) proxy.

Exposes OpenAI-compatible chat and completion jobs. TabbyAPI itself listens
only on 127.0.0.1:5000 — the official web UI is not started.

Local dry run (no GPU, no weights, no TabbyAPI process):

    python handler.py --test_input '{"input": {"dry_run": true, "messages": [{"role": "user", "content": "Reply with the single word pong."}]}}'
"""

from __future__ import annotations

import logging
import os
import sys
import time
import traceback
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src import __version__  # noqa: E402
from src.config import ConfigError, resolve_config  # noqa: E402
from src.models import ModelError, ensure_weights, local_model_name  # noqa: E402
from src.outputs import build_result, choice_reasoning, choice_text, gpu_info  # noqa: E402
from src.paths import TABBYAPI_SHA, has_volume, models_root  # noqa: E402
from src.secret_utils import RedactFilter, get_hf_token, redact  # noqa: E402
from src.tabby import (  # noqa: E402
    TabbyError,
    TabbyServer,
    render_tabby_config,
    wait_until_ready,
    write_tabby_config,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
for h in logging.getLogger().handlers:
    h.addFilter(RedactFilter())
log = logging.getLogger("tabbyapi-worker")

_SERVER: TabbyServer | None = None
_BOOT_WARNINGS: list[str] = []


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


def _server() -> TabbyServer:
    global _SERVER
    if _SERVER is None:
        _SERVER = TabbyServer(logger=lambda m: log.info("%s", m))
    return _SERVER


def handler(job: dict) -> dict[str, Any]:
    result = _handle(job)
    # Keep the EXL3 model in worker memory across jobs.
    result["refresh_worker"] = False
    return result


def _ensure_runtime(cfg, token: str | None, progress) -> str:
    """Download weights if needed, start TabbyAPI, load the requested model.

    Returns the TabbyAPI model_name (folder under model_dir).
    """
    progress({"stage": "ensuring_weights", "model_id": cfg.model_id, "revision": cfg.revision})
    loc = ensure_weights(cfg.model_id, cfg.revision, token=token, progress=progress)
    model_name = local_model_name(loc.model_id, loc.revision)
    root = models_root()
    yaml_text = render_tabby_config(
        model_dir=root,
        model_name=model_name,
        max_seq_len=cfg.max_seq_len,
        cache_size=cfg.cache_size,
        cache_mode=cfg.cache_mode,
        host=cfg.host,
        port=cfg.port,
    )
    write_tabby_config(yaml_text)
    server = _server()
    server.host = cfg.host
    server.port = cfg.port
    progress({"stage": "starting_tabbyapi"})
    server.start(timeout=180)
    # Load is required: a /v1/model/load request is ephemeral and must carry
    # max_seq_len + cache_size even if config.yml already has them.
    progress({"stage": "loading_model", "model_name": model_name})
    server.load_model(
        model_name=model_name,
        max_seq_len=cfg.max_seq_len,
        cache_size=cfg.cache_size,
        cache_mode=cfg.cache_mode,
        timeout=max(120, cfg.request_timeout),
    )
    wait_until_ready(cfg.host, cfg.port, timeout=60, require_healthy=True)
    return model_name


def _openai_body(cfg, model_name: str) -> dict[str, Any]:
    body: dict[str, Any] = dict(cfg.passthrough)
    body["model"] = model_name
    body["stream"] = False if not cfg.stream else True
    if cfg.stop is not None:
        body["stop"] = cfg.stop
    if cfg.kind == "chat":
        body["messages"] = cfg.messages
    else:
        body["prompt"] = cfg.prompt
    return body


def _handle(job: dict) -> dict[str, Any]:
    started = time.time()
    try:
        cfg = resolve_config(job.get("input") or {})
    except (ConfigError, ModelError) as exc:
        return {"error": f"invalid input: {exc}", "refresh_worker": False}

    token = get_hf_token()
    progress = _progress_fn(job)
    warnings = list(_BOOT_WARNINGS) + list(cfg.warnings)
    if not has_volume():
        warnings.append(
            "no network volume: default Qwen3-8B-exl3 4.0bpw weights (~4.85 GiB) "
            "are re-downloaded on every cold start (attach a volume to cache them "
            "under /runpod-volume/tabbyapi/models)"
        )

    public = cfg.public_dict()
    if cfg.dry_run:
        return build_result(
            openai_body=None,
            config=public,
            worker_version=__version__,
            gpu=gpu_info(),
            started=started,
            warnings=warnings,
            extra={
                "dry_run": True,
                "status": "ok",
                "tabbyapi_sha": TABBYAPI_SHA,
            },
        )

    gpu = gpu_info()
    if not gpu.get("gpu"):
        return build_result(
            openai_body=None,
            config=public,
            worker_version=__version__,
            gpu=gpu,
            started=started,
            warnings=warnings,
            error="no CUDA GPU visible to the worker",
        )

    try:
        model_name = _ensure_runtime(cfg, token, progress)
    except (ModelError, TabbyError) as exc:
        log.error("runtime setup failed: %s", redact(traceback.format_exc()))
        return build_result(
            openai_body=None,
            config=public,
            worker_version=__version__,
            gpu=gpu,
            started=started,
            warnings=warnings,
            error=str(exc),
        )
    except Exception as exc:
        log.error("runtime setup crashed: %s", redact(traceback.format_exc()))
        return build_result(
            openai_body=None,
            config=public,
            worker_version=__version__,
            gpu=gpu,
            started=started,
            warnings=warnings,
            error=f"runtime setup crashed: {redact(str(exc)).splitlines()[0][:400]}",
        )

    body = _openai_body(cfg, model_name)
    progress({"stage": "generating", "kind": cfg.kind})
    try:
        server = _server()
        if cfg.kind == "chat":
            openai_body = server.chat_completions(body, timeout=cfg.request_timeout, stream=cfg.stream)
        else:
            openai_body = server.completions(body, timeout=cfg.request_timeout, stream=cfg.stream)
    except TabbyError as exc:
        log.error("generation failed: %s", redact(traceback.format_exc()))
        return build_result(
            openai_body=None,
            config=public,
            worker_version=__version__,
            gpu=gpu,
            started=started,
            warnings=warnings,
            error=str(exc),
        )
    except Exception as exc:
        log.error("generation crashed: %s", redact(traceback.format_exc()))
        return build_result(
            openai_body=None,
            config=public,
            worker_version=__version__,
            gpu=gpu,
            started=started,
            warnings=warnings,
            error=f"generation crashed: {redact(str(exc)).splitlines()[0][:400]}",
        )

    text = choice_text(openai_body or {})
    reasoning = choice_reasoning(openai_body or {})
    if not (text or "").strip():
        if (reasoning or "").strip():
            warnings.append(
                "message.content is empty, but reasoning_content is present "
                "(Qwen3-style thinking). Set enable_thinking=false or raise "
                "max_tokens if you need the final answer in content."
            )
        else:
            warnings.append("model returned an empty choices[0] message/text")
            return build_result(
                openai_body=openai_body,
                config=public,
                worker_version=__version__,
                gpu=gpu,
                started=started,
                warnings=warnings,
                error="empty model response",
            )

    if cfg.stream:
        warnings.append(
            "stream=true was folded into a single job result so the Runpod job "
            "does not hang on an SSE connection"
        )

    return build_result(
        openai_body=openai_body,
        config=public,
        worker_version=__version__,
        gpu=gpu,
        started=started,
        warnings=warnings,
        extra={"tabbyapi_sha": TABBYAPI_SHA},
    )


if __name__ == "__main__":
    # Support `python handler.py --test_input '{...}'` for a local dry run
    # without starting the Runpod SDK loop.
    if "--test_input" in sys.argv:
        import json

        raw = sys.argv[sys.argv.index("--test_input") + 1]
        if raw.startswith("@"):
            payload = json.load(open(raw[1:], encoding="utf-8"))
        else:
            payload = json.loads(raw)
        if "input" not in payload:
            payload = {"input": payload}
        out = handler(payload)
        print(json.dumps(out, indent=2))
    else:
        import runpod

        runpod.serverless.start({"handler": handler})
