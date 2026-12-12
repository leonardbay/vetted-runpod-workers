"""vLLM chat wrapper that returns an OpenAI-compatible chat.completions body.

The official chat template is applied by vLLM. Image resizing is done only
through the model's processor (`mm_processor_kwargs` size longest/shortest
edge). We do not also run qwen-vl-utils process_vision_info resizing.

vLLM is imported lazily so unit tests can mock this module without the wheel.
"""

from __future__ import annotations

import logging
import os
import threading
import time
import uuid
from dataclasses import dataclass
from typing import Any, Callable, Protocol

from .paths import DEFAULT_DTYPE
from .secret_utils import redact

log = logging.getLogger(__name__)

Progress = Callable[[dict], None]


class InferenceError(RuntimeError):
    pass


@dataclass
class Sampling:
    max_tokens: int
    temperature: float
    top_p: float
    top_k: int
    greedy: bool
    seed: int | None
    stop: list[str] | None


class ChatEngine(Protocol):
    model_id: str

    def chat(self, messages: list[dict[str, Any]], sampling: Sampling) -> dict[str, Any]:
        ...


def gpu_info() -> dict[str, Any]:
    info: dict[str, Any] = {"gpu": False}
    try:
        import torch
        info["cuda_available"] = bool(torch.cuda.is_available())
        if torch.cuda.is_available():
            idx = 0
            info["gpu"] = True
            info["name"] = torch.cuda.get_device_name(idx)
            info["memory_gb"] = round(torch.cuda.get_device_properties(idx).total_memory / 2**30, 2)
            info["cuda"] = getattr(torch.version, "cuda", None)
    except Exception as exc:
        info["error"] = redact(str(exc)).splitlines()[0][:200]
    return info


def openai_completion(
    *,
    model: str,
    text: str,
    usage: dict[str, int] | None = None,
    finish_reason: str = "stop",
    completion_id: str | None = None,
) -> dict[str, Any]:
    return {
        "id": completion_id or f"chatcmpl-{uuid.uuid4().hex[:24]}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": text},
                "finish_reason": finish_reason,
            }
        ],
        "usage": usage or {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
        },
    }


def sampling_from_config(cfg) -> Sampling:
    seed = cfg.seed
    if seed is None or int(seed) < 0:
        seed = None
    else:
        seed = int(seed)
    temperature = 0.0 if cfg.greedy else float(cfg.temperature)
    return Sampling(
        max_tokens=int(cfg.max_tokens),
        temperature=temperature,
        top_p=float(cfg.top_p),
        top_k=int(cfg.top_k),
        greedy=bool(cfg.greedy) or temperature <= 0,
        seed=seed,
        stop=list(cfg.stop) if getattr(cfg, "stop", None) else None,
    )


# Process-wide engine so refresh_worker=false actually keeps vLLM in memory.
_lock = threading.Lock()
_engine: "VLLMEngine | None" = None
_engine_key: tuple | None = None


def engine_key(cfg) -> tuple:
    return (
        cfg.model_id,
        cfg.model_revision,
        int(cfg.max_model_len),
        int(cfg.max_pixels),
        int(cfg.min_pixels),
        round(float(cfg.gpu_memory_utilization), 3),
    )


def _gpu_share_for_pool(share: float) -> float:
    pool_mib = os.environ.get("LANGPU_VRAM_MIB")
    if not pool_mib:
        return share
    import torch

    card_mib = torch.cuda.get_device_properties(0).total_memory / 2**20
    fitted = min(share, share * int(pool_mib) / card_mib)
    log.info("gpu_memory_utilization %.4f: %s of the %s MiB pool on a %.0f MiB card", fitted, share, pool_mib, card_mib)
    return fitted


class VLLMEngine:
    """Thin wrapper around vLLM's in-process LLM.chat()."""

    def __init__(self, model_path: str, cfg) -> None:
        try:
            from vllm import LLM
        except Exception as exc:
            raise InferenceError(
                f"vLLM is not available in this environment: {redact(str(exc)).splitlines()[0][:300]}"
            ) from exc

        # Only the official processor resize path is enabled (size longest/shortest
        # edge). Do not also pass qwen-vl-utils resized tensors.
        mm_processor_kwargs = {
            "min_pixels": int(cfg.min_pixels),
            "max_pixels": int(cfg.max_pixels),
            "size": {
                "shortest_edge": int(cfg.min_pixels),
                "longest_edge": int(cfg.max_pixels),
            },
        }
        log.info(
            "starting vLLM %s revision=%s max_model_len=%s pixels=%s..%s",
            cfg.model_id, cfg.model_revision, cfg.max_model_len, cfg.min_pixels, cfg.max_pixels,
        )
        # Prefer the local snapshot when we have one, but report the Hub id
        # as the OpenAI "model" field.
        self.model_id = cfg.model_id
        self.revision = cfg.model_revision
        kwargs: dict[str, Any] = {
            "model": model_path,
            "dtype": DEFAULT_DTYPE,
            "tensor_parallel_size": 1,
            "mm_encoder_tp_mode": "data",
            "max_model_len": int(cfg.max_model_len),
            "gpu_memory_utilization": _gpu_share_for_pool(float(cfg.gpu_memory_utilization)),
            "mm_processor_kwargs": mm_processor_kwargs,
            "trust_remote_code": False,
        }
        # revision is only meaningful when `model` is a Hub id, not a local dir
        # that already is the pinned snapshot.
        if not os.path.isdir(model_path):
            kwargs["revision"] = cfg.model_revision
        try:
            self._llm = LLM(**kwargs)
        except TypeError as exc:
            # Older / newer vLLM may not accept mm_encoder_tp_mode or the nested
            # size kwarg. Retry with the official pixel names only.
            log.warning("vLLM LLM() rejected kwargs (%s); retrying with a slimmer config", exc)
            kwargs.pop("mm_encoder_tp_mode", None)
            kwargs["mm_processor_kwargs"] = {
                "min_pixels": int(cfg.min_pixels),
                "max_pixels": int(cfg.max_pixels),
            }
            try:
                self._llm = LLM(**kwargs)
            except Exception as exc2:
                raise InferenceError(
                    f"failed to start vLLM: {redact(str(exc2)).splitlines()[0][:400]}"
                ) from exc2
        except Exception as exc:
            raise InferenceError(
                f"failed to start vLLM: {redact(str(exc)).splitlines()[0][:400]}"
            ) from exc

    def chat(self, messages: list[dict[str, Any]], sampling: Sampling) -> dict[str, Any]:
        from vllm import SamplingParams

        kwargs: dict[str, Any] = {
            "max_tokens": sampling.max_tokens,
            "temperature": 0.0 if sampling.greedy else sampling.temperature,
        }
        if not sampling.greedy:
            kwargs["top_p"] = sampling.top_p
            if sampling.top_k and sampling.top_k > 0:
                kwargs["top_k"] = sampling.top_k
        else:
            kwargs["top_p"] = 1.0
            kwargs["top_k"] = -1
        if sampling.seed is not None:
            kwargs["seed"] = sampling.seed
        if sampling.stop:
            kwargs["stop"] = sampling.stop
        params = SamplingParams(**kwargs)
        try:
            outputs = self._llm.chat(messages, params, use_tqdm=False)
        except Exception as exc:
            raise InferenceError(
                f"vLLM chat failed: {redact(str(exc)).splitlines()[0][:400]}"
            ) from exc
        if not outputs:
            raise InferenceError("vLLM returned no outputs")
        out = outputs[0]
        text = ""
        finish = "stop"
        if getattr(out, "outputs", None):
            text = out.outputs[0].text or ""
            finish = getattr(out.outputs[0], "finish_reason", None) or "stop"
        usage = _usage_from_output(out)
        return openai_completion(model=self.model_id, text=text, usage=usage, finish_reason=str(finish))


def _usage_from_output(out: Any) -> dict[str, int]:
    prompt = getattr(out, "prompt_token_ids", None)
    prompt_tokens = len(prompt) if prompt is not None else 0
    completion_tokens = 0
    if getattr(out, "outputs", None):
        ids = getattr(out.outputs[0], "token_ids", None)
        if ids is not None:
            completion_tokens = len(ids)
    # vLLM RequestOutput may also expose a usage object on newer versions.
    usage_obj = getattr(out, "usage", None)
    if usage_obj is not None:
        prompt_tokens = int(getattr(usage_obj, "prompt_tokens", prompt_tokens) or prompt_tokens)
        completion_tokens = int(getattr(usage_obj, "completion_tokens", completion_tokens) or completion_tokens)
    return {
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": prompt_tokens + completion_tokens,
    }


def get_engine(cfg, model_path: str, progress: Progress | None = None) -> ChatEngine:
    """Return a process-wide engine, starting vLLM on first use.

    If a later job asks for a different model / context / pixel budget, the
    existing engine is replaced (expensive). Same-key jobs reuse it.
    """
    global _engine, _engine_key
    key = engine_key(cfg)
    with _lock:
        if _engine is not None and _engine_key == key:
            return _engine
        if _engine is not None and _engine_key != key:
            log.warning("replacing vLLM engine (%s -> %s); this reloads the model", _engine_key, key)
            _engine = None
            _engine_key = None
        if progress:
            progress({"stage": "starting_vllm", "model": cfg.model_id})
        _engine = VLLMEngine(model_path, cfg)
        _engine_key = key
        return _engine


def reset_engine() -> None:
    """Test helper: drop the process-wide engine."""
    global _engine, _engine_key
    with _lock:
        _engine = None
        _engine_key = None


def set_engine(engine: ChatEngine | None, key: tuple | None = None) -> None:
    """Test helper: inject a mock engine."""
    global _engine, _engine_key
    with _lock:
        _engine = engine  # type: ignore[assignment]
        _engine_key = key
