"""Input schema for the headless Qwen3-VL OpenAI-compatible API worker.

Every parameter comes from (highest priority first):

1. the job ``input`` object,
2. an environment variable (what the Runpod Hub deploy form sets),
3. the preset defaults,
4. the built-in default.

Dependency-free so it can be unit-tested and used for a dry run without a GPU.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Any, Mapping

from .paths import (
    DEFAULT_GPU_MEMORY_UTILIZATION,
    DEFAULT_MAX_MODEL_LEN,
    DEFAULT_MAX_PIXELS,
    DEFAULT_MIN_PIXELS,
    DEFAULT_MODEL_ID,
    DEFAULT_MODEL_REVISION,
    MODEL_REVISIONS,
)
from .presets import TASKS, assemble_prompt

HF_REPO_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*$")
URL_RE = re.compile(r"^https?://\S+$")
DATA_URL_RE = re.compile(r"^data:[^;]+;base64,", re.IGNORECASE)
RUN_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
PACKAGED_PATH_RE = re.compile(
    r"^(?:file://)?(?:/app/examples/|examples/)[\w./-]+$",
)

TRUE_STRINGS = {"1", "true", "yes", "y", "on", "enabled"}
FALSE_STRINGS = {"0", "false", "no", "n", "off", "disabled", ""}

MAX_TOKENS_DEFAULT = 512
MAX_MODEL_LEN_CAP = 32768  # native 256K is not usable on a 24 GB 4090

PRESETS: dict[str, dict[str, Any]] = {
    "default": {
        "task": "ocr",
        "max_tokens": 512,
        "greedy": False,
    },
    "ocr": {
        "task": "ocr",
        "max_tokens": 512,
        "greedy": False,
    },
    "quick": {
        "task": "ocr",
        "max_tokens": 256,
        "greedy": True,
    },
    "document": {
        "task": "document",
        "max_tokens": 1024,
        "greedy": False,
    },
    "vqa": {
        "task": "vqa",
        "max_tokens": 256,
        "greedy": False,
    },
    "screenshot": {
        "task": "screenshot",
        "max_tokens": 512,
        "greedy": False,
    },
}


@dataclass(frozen=True)
class Param:
    name: str
    type: type
    default: Any
    env: str | None = None
    min: float | None = None
    max: float | None = None
    choices: tuple | None = None
    help: str = ""


PARAMS: list[Param] = [
    Param("image_url", str, "", "IMAGE_URL",
          help="https URL or data-URL of a single image. Use instead of, or together with, dataset_url / messages."),
    Param("dataset_url", str, "", "DATASET_URL",
          help="https URL of a .zip / .tar(.gz) of images (or PDFs). Batch mode: one completion per file."),
    Param("video_url", str, "", "VIDEO_URL",
          help="Optional https URL of a video (should-path; not used in smoke tests)."),
    Param("model_id", str, DEFAULT_MODEL_ID, "MODEL_ID",
          help="Hugging Face model id. Default is Qwen3-VL-4B-Instruct. 2B and 8B Instruct are optional."),
    Param("model_revision", str, DEFAULT_MODEL_REVISION, "MODEL_REVISION",
          help="Pinned weights revision. Do not switch to a floating main."),
    Param("task", str, "ocr", "TASK", choices=TASKS,
          help="Helper/batch preset: ocr, document, vqa, screenshot, or custom. Ignored when messages are provided."),
    Param("prompt", str, "", "PROMPT",
          help="Custom user text. Overrides the task preset. Ignored when messages are provided."),
    Param("question", str, "", "QUESTION",
          help="Required for task=vqa (unless prompt is set). A single question."),
    Param("max_tokens", int, MAX_TOKENS_DEFAULT, "MAX_TOKENS", min=1, max=8192,
          help="Maximum new tokens for the completion (OpenAI name)."),
    Param("greedy", bool, False, "GREEDY",
          help="Greedy decoding (temperature 0). Convenient for smoke tests."),
    Param("temperature", float, 0.7, "TEMPERATURE", min=0.0, max=2.0),
    Param("top_p", float, 0.8, "TOP_P", min=0.0, max=1.0),
    Param("top_k", int, 20, "TOP_K", min=0, max=1000,
          help="Top-k. Official generation_config default is 20. 0 disables top-k."),
    Param("seed", int, -1, "SEED", min=-1,
          help="Sampling seed. -1 leaves it unset."),
    Param("max_pixels", int, DEFAULT_MAX_PIXELS, "MAX_PIXELS", min=32 * 32, max=16_777_216,
          help="Processor longest_edge in pixels. Default is the official 1280*32*32 budget, not 16.7M."),
    Param("min_pixels", int, DEFAULT_MIN_PIXELS, "MIN_PIXELS", min=32 * 32, max=16_777_216,
          help="Processor shortest_edge in pixels. Default is the official 256*32*32 budget."),
    Param("max_model_len", int, DEFAULT_MAX_MODEL_LEN, "MAX_MODEL_LEN", min=1024, max=MAX_MODEL_LEN_CAP,
          help="vLLM --max-model-len. Default 16384. The native 256K window is not usable on a 24 GB GPU."),
    Param("gpu_memory_utilization", float, DEFAULT_GPU_MEMORY_UTILIZATION,
          "GPU_MEMORY_UTILIZATION", min=0.5, max=0.98),
    Param("hf_repo_id", str, "", "HF_OUTPUT_REPO",
          help="Upload the batch JSON here (needs HF_TOKEN with write)."),
    Param("hf_private", bool, True, "HF_PRIVATE"),
    Param("upload_url", str, "", None, help="Presigned HTTP PUT URL for the batch JSON."),
    Param("upload_to_bucket", bool, True, "UPLOAD_TO_BUCKET",
          help="If BUCKET_* env vars are set, upload the artifacts and return URLs."),
    Param("run_name", str, "", "RUN_NAME",
          help="Folder name for batch outputs. Default: the Runpod job id."),
    Param("dry_run", bool, False, "DRY_RUN",
          help="Resolve input and check that weights are reachable. No GPU work."),
    Param("preset", str, "default", "PRESET", choices=tuple(PRESETS),
          help="Named defaults: default/ocr, quick (greedy), document, vqa, screenshot."),
]

PARAM_BY_NAME = {p.name: p for p in PARAMS}

ALIASES = {
    "dataset": "dataset_url",
    "zip_url": "dataset_url",
    "image": "image_url",
    "url": "image_url",
    "model": "model_id",
    "max_new_tokens": "max_tokens",
    "output_repo": "hf_repo_id",
    "presigned_url": "upload_url",
    "longest_edge": "max_pixels",
    "shortest_edge": "min_pixels",
    "q": "question",
    "stop": "stop",  # handled as a special field
}

# Keys that must never be treated as regular params (list / structured input).
STRUCTURED_KEYS = {"messages", "image_urls", "files", "stop"}

BANNED_SECRET_KEYS = {
    "hf_token", "token", "authorization", "api_key", "secret", "password",
    "aws_secret_access_key", "bucket_secret_access_key", "dashscope_api_key",
    "runpod_api_key",
}


class ConfigError(ValueError):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


@dataclass
class ResolvedConfig:
    values: dict[str, Any]
    sources: dict[str, str] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    prompt_text: str = ""
    messages: list[dict[str, Any]] | None = None
    image_urls: list[str] = field(default_factory=list)
    stop: list[str] | None = None

    def __getattr__(self, item: str) -> Any:
        try:
            return self.values[item]
        except KeyError as exc:  # pragma: no cover
            raise AttributeError(item) from exc

    @property
    def is_batch(self) -> bool:
        return bool(self.values.get("dataset_url"))

    @property
    def is_chat(self) -> bool:
        return bool(self.messages)

    def public_dict(self) -> dict[str, Any]:
        out = dict(self.values)
        if out.get("upload_url"):
            out["upload_url"] = "<presigned url>"
        out["prompt"] = self.prompt_text
        out["dtype"] = "bfloat16"
        out["max_pixels"] = int(out.get("max_pixels") or DEFAULT_MAX_PIXELS)
        out["min_pixels"] = int(out.get("min_pixels") or DEFAULT_MIN_PIXELS)
        out["max_model_len"] = int(out.get("max_model_len") or DEFAULT_MAX_MODEL_LEN)
        out["has_messages"] = bool(self.messages)
        out["image_url_count"] = len(self.image_urls) + (1 if out.get("image_url") else 0)
        if self.messages is not None:
            out["message_count"] = len(self.messages)
        return out


def _coerce(param: Param, raw: Any) -> Any:
    t = param.type
    if t is bool:
        if isinstance(raw, bool):
            return raw
        if isinstance(raw, (int, float)) and raw in (0, 1):
            return bool(raw)
        s = str(raw).strip().lower()
        if s in TRUE_STRINGS:
            return True
        if s in FALSE_STRINGS:
            return False
        raise ValueError(f"{param.name}: expected boolean, got {raw!r}")
    if t is int:
        if isinstance(raw, bool):
            raise ValueError(f"{param.name}: expected integer, got boolean")
        if isinstance(raw, float):
            if not raw.is_integer():
                raise ValueError(f"{param.name}: expected integer, got {raw!r}")
            return int(raw)
        s = str(raw).strip()
        try:
            return int(float(s)) if re.fullmatch(r"-?\d+(\.0+)?", s) else int(s)
        except ValueError as exc:
            raise ValueError(f"{param.name}: expected integer, got {raw!r}") from exc
    if t is float:
        if isinstance(raw, bool):
            raise ValueError(f"{param.name}: expected number, got boolean")
        if isinstance(raw, (int, float)):
            return float(raw)
        try:
            return float(str(raw).strip())
        except ValueError as exc:
            raise ValueError(f"{param.name}: expected number, got {raw!r}") from exc
    if t is str:
        if not isinstance(raw, (str, int, float)) or isinstance(raw, bool):
            raise ValueError(f"{param.name}: expected string")
        return str(raw).strip()
    raise TypeError(t)  # pragma: no cover


def _reject_disallowed_model(model_id: str) -> str | None:
    mid = model_id.strip()
    lowered = mid.lower()
    if "qwen2.5" in lowered or "qwen2-5" in lowered or "qwen2_5" in lowered:
        return (
            "Qwen2.5-VL is not supported (the 3B weights use the Qwen Research License, "
            "non-commercial). Use Qwen3-VL-4B/2B/8B-Instruct."
        )
    if "florence" in lowered:
        return "Florence-2 is not part of this worker"
    if "thinking" in lowered:
        return "Thinking checkpoints are not supported in v1; use an Instruct model"
    if any(tok in lowered for tok in ("32b", "30b-a3b", "30b_a3b", "235b", "moe")):
        return (
            "32B / MoE / 235B checkpoints are not supported in v1; "
            "use Qwen3-VL-4B-Instruct (default) or the 2B/8B Instruct option"
        )
    if mid not in MODEL_REVISIONS:
        allowed = ", ".join(MODEL_REVISIONS)
        return f"model_id: expected one of {allowed}, got {mid!r}"
    return None


def _looks_like_url_or_data(value: str) -> bool:
    return bool(URL_RE.match(value) or DATA_URL_RE.match(value) or PACKAGED_PATH_RE.match(value))


def _normalize_stop(raw: Any) -> list[str] | None:
    if raw is None or raw == "":
        return None
    if isinstance(raw, str):
        return [raw]
    if isinstance(raw, (list, tuple)) and all(isinstance(x, str) for x in raw):
        return [s for s in raw if s]
    raise ValueError("stop must be a string or a list of strings")


def _normalize_image_urls(raw: Any) -> list[str]:
    if raw is None or raw == "":
        return []
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, (list, tuple)):
        raise ValueError("image_urls must be a list of URLs or data-URLs")
    out: list[str] = []
    for item in raw:
        if not isinstance(item, str) or not item.strip():
            raise ValueError("image_urls entries must be non-empty strings")
        value = item.strip()
        if not _looks_like_url_or_data(value):
            raise ValueError("image_urls entries must be http(s) or data-URLs")
        out.append(value)
    return out


def _validate_messages(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list) or not raw:
        raise ValueError("messages must be a non-empty list of OpenAI-style chat messages")
    cleaned: list[dict[str, Any]] = []
    for i, msg in enumerate(raw):
        if not isinstance(msg, dict):
            raise ValueError(f"messages[{i}] must be an object")
        role = str(msg.get("role") or "").strip().lower()
        if role not in {"system", "user", "assistant"}:
            raise ValueError(f"messages[{i}].role must be system, user, or assistant")
        content = msg.get("content")
        if content is None:
            raise ValueError(f"messages[{i}].content is required")
        if isinstance(content, str):
            cleaned.append({"role": role, "content": content})
            continue
        if not isinstance(content, list) or not content:
            raise ValueError(f"messages[{i}].content must be a string or a non-empty list of parts")
        parts: list[dict[str, Any]] = []
        for j, part in enumerate(content):
            if not isinstance(part, dict):
                raise ValueError(f"messages[{i}].content[{j}] must be an object")
            ptype = str(part.get("type") or "").strip().lower()
            if ptype in {"text", "input_text"}:
                text = part.get("text")
                if not isinstance(text, str):
                    raise ValueError(f"messages[{i}].content[{j}].text must be a string")
                parts.append({"type": "text", "text": text})
            elif ptype in {"image_url", "image", "input_image"}:
                url = part.get("image_url", part.get("url", part.get("image")))
                if isinstance(url, dict):
                    url = url.get("url")
                if not isinstance(url, str) or not url.strip():
                    raise ValueError(f"messages[{i}].content[{j}] needs an image_url.url")
                url = url.strip()
                if not _looks_like_url_or_data(url):
                    raise ValueError(
                        f"messages[{i}].content[{j}].image_url must be an http(s) or data-URL"
                    )
                parts.append({"type": "image_url", "image_url": {"url": url}})
            elif ptype in {"video_url", "video"}:
                url = part.get("video_url", part.get("url", part.get("video")))
                if isinstance(url, dict):
                    url = url.get("url")
                if not isinstance(url, str) or not URL_RE.match(url.strip()):
                    raise ValueError(f"messages[{i}].content[{j}].video_url must be an http(s) URL")
                parts.append({"type": "video_url", "video_url": {"url": url.strip()}})
            else:
                raise ValueError(
                    f"messages[{i}].content[{j}].type must be text, image_url, or video_url"
                )
        cleaned.append({"role": role, "content": parts})
    return cleaned


def resolve_config(job_input: Mapping[str, Any] | None,
                   env: Mapping[str, str] | None = None) -> ResolvedConfig:
    env = dict(os.environ if env is None else env)
    raw_in = dict(job_input or {})
    errors: list[str] = []
    warnings: list[str] = []

    # Tokens / secrets must never arrive in the job input.
    lowered_keys = {str(k).lower() for k in raw_in}
    for banned in BANNED_SECRET_KEYS:
        if banned in lowered_keys:
            errors.append("secrets must not be sent in the job input; use Runpod secrets / env")
            break

    # Caption-worker contract is not accepted as the primary API.
    if any(k in lowered_keys for k in ("overwrite", "prepend", "append", "return_captions_in_response")):
        warnings.append(
            "caption-worker fields (overwrite/prepend/append/sidecar options) are ignored; "
            "this is an OpenAI-compatible API, not runpod-qwen-vl-caption"
        )

    normalized_input: dict[str, Any] = {}
    for key, val in raw_in.items():
        name = ALIASES.get(key, key)
        if name in normalized_input and name != key:
            warnings.append(f"alias {key} ignored; {name} already set")
            continue
        normalized_input[name] = val

    preset_name = "default"
    for candidate, _source in (
        (normalized_input.get("preset"), "input"),
        (env.get("PRESET"), "env"),
    ):
        if candidate is not None and str(candidate).strip() != "":
            name = str(candidate).strip().lower()
            if name not in PRESETS:
                errors.append(
                    f"preset: unknown value {candidate!r} "
                    "(use default, ocr, quick, document, vqa, or screenshot)"
                )
            else:
                preset_name = name
            break

    preset = dict(PRESETS[preset_name])
    values: dict[str, Any] = {}
    sources: dict[str, str] = {}

    for param in PARAMS:
        raw = None
        source = "default"
        if param.name in normalized_input and normalized_input[param.name] is not None and normalized_input[param.name] != "":
            raw = normalized_input[param.name]
            source = "input"
        elif param.env and env.get(param.env) not in (None, ""):
            raw = env[param.env]
            source = "env"
        elif param.name in preset:
            raw = preset[param.name]
            source = f"preset:{preset_name}"
        else:
            raw = param.default
            source = "default"

        if raw is None:
            values[param.name] = param.default
            sources[param.name] = source
            continue
        try:
            val = _coerce(param, raw)
            if param.name in {"task", "preset"}:
                val = str(val).strip().lower()
            if param.choices and val not in param.choices:
                raise ValueError(f"{param.name}: expected one of {param.choices}, got {val!r}")
            if param.min is not None and isinstance(val, (int, float)) and val < param.min:
                raise ValueError(f"{param.name}: {val} is below the minimum {param.min}")
            if param.max is not None and isinstance(val, (int, float)) and val > param.max:
                raise ValueError(f"{param.name}: {val} is above the maximum {param.max}")
            values[param.name] = val
            sources[param.name] = source
        except ValueError as exc:
            errors.append(str(exc))

    messages = None
    if "messages" in normalized_input and normalized_input["messages"] not in (None, "", []):
        try:
            messages = _validate_messages(normalized_input["messages"])
            sources["messages"] = "input"
        except ValueError as exc:
            errors.append(str(exc))

    image_urls: list[str] = []
    if "image_urls" in normalized_input or "files" in normalized_input:
        try:
            image_urls = _normalize_image_urls(
                normalized_input.get("image_urls") or normalized_input.get("files")
            )
            sources["image_urls"] = "input"
        except ValueError as exc:
            errors.append(str(exc))

    stop = None
    if "stop" in normalized_input:
        try:
            stop = _normalize_stop(normalized_input["stop"])
            sources["stop"] = "input"
        except ValueError as exc:
            errors.append(str(exc))

    if values.get("image_url"):
        if not _looks_like_url_or_data(values["image_url"]):
            errors.append("image_url must be an http(s) URL or a data-URL")
    if values.get("dataset_url"):
        if not (URL_RE.match(values["dataset_url"]) or PACKAGED_PATH_RE.match(values["dataset_url"])):
            errors.append("dataset_url must be an http(s) URL or a packaged examples/ path")
    if values.get("video_url") and not URL_RE.match(values["video_url"]):
        errors.append("video_url must be an http(s) URL")
    if values.get("upload_url") and not URL_RE.match(values["upload_url"]):
        errors.append("upload_url must be an http(s) URL")
    if values.get("hf_repo_id") and not HF_REPO_RE.match(values["hf_repo_id"]):
        errors.append("hf_repo_id must look like 'user/repo'")
    if values.get("run_name") and not RUN_NAME_RE.match(values["run_name"]):
        errors.append("run_name may only contain letters, digits, '.', '_' and '-'")

    mid_err = _reject_disallowed_model(values.get("model_id") or "") if values.get("model_id") else None
    if mid_err:
        errors.append(mid_err)
    else:
        mid = values.get("model_id")
        if mid in MODEL_REVISIONS:
            pinned = MODEL_REVISIONS[mid]
            if sources.get("model_revision") == "default" or not values.get("model_revision"):
                values["model_revision"] = pinned
                sources["model_revision"] = "pin"
            elif values.get("model_revision") != pinned:
                warnings.append(
                    f"model_revision {values['model_revision']!r} differs from the documented pin "
                    f"{pinned} for {mid}; using the caller-supplied revision"
                )

    if values.get("min_pixels") and values.get("max_pixels") and values["min_pixels"] > values["max_pixels"]:
        errors.append("min_pixels must be <= max_pixels")

    if values.get("max_model_len") and values["max_model_len"] > MAX_MODEL_LEN_CAP:
        errors.append(f"max_model_len cannot exceed {MAX_MODEL_LEN_CAP} on this worker (native 256K is not enabled)")

    if values.get("model_id") == "Qwen/Qwen3-VL-8B-Instruct":
        warnings.append(
            "8B Instruct is optional and tight on 24 GB; keep max_model_len and the pixel budget low. "
            "It is not the default and not used for smoke tests."
        )

    if values.get("greedy"):
        values["temperature"] = 0.0
        sources["temperature"] = "greedy"

    has_media = bool(
        messages
        or values.get("image_url")
        or values.get("dataset_url")
        or values.get("video_url")
        or image_urls
    )
    if not has_media and not values.get("dry_run"):
        errors.append(
            "provide OpenAI messages, image_url / image_urls, dataset_url, or video_url"
        )

    prompt_text = ""
    if not errors:
        if messages:
            prompt_text = ""
            if values.get("prompt") or values.get("question"):
                warnings.append("prompt/question/task presets are ignored when messages are provided")
        else:
            try:
                prompt_text, prompt_warnings = assemble_prompt(
                    task=values.get("task") or "ocr",
                    custom_prompt=values.get("prompt") or None,
                    question=values.get("question") or None,
                )
                warnings.extend(prompt_warnings)
            except ValueError as exc:
                errors.append(str(exc))

    if errors:
        raise ConfigError(errors)

    values["preset"] = preset_name
    sources.setdefault("preset", "default" if preset_name == "default" else sources.get("preset", "input"))
    return ResolvedConfig(
        values=values,
        sources=sources,
        warnings=warnings,
        prompt_text=prompt_text,
        messages=messages,
        image_urls=image_urls,
        stop=stop,
    )
