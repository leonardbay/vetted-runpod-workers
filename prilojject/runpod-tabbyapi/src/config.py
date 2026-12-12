"""Job input schema for the headless TabbyAPI / ExLlamaV3 worker.

Priority (highest first): job input > environment (Hub form) > built-in defaults.

``max_seq_len`` and ``cache_size`` are always set. Leaving cache allocation to
TabbyAPI's inheritance from a huge model ``config.json`` can OOM even a small
model (TabbyAPI issue #497).
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Any, Mapping

from .models import (
    FLASH_NEXT_REPOS,
    LLAMA31_REPOS,
    model_warnings,
    resolve_revision,
)
from .paths import (
    DEFAULT_CACHE_MODE,
    DEFAULT_CACHE_SIZE,
    DEFAULT_HOST,
    DEFAULT_MAX_SEQ_LEN,
    DEFAULT_MODEL_ID,
    DEFAULT_MODEL_REVISION,
    DEFAULT_PORT,
)
from .secret_utils import FORBIDDEN_INPUT_KEYS, find_forbidden_input_keys

TRUE_STRINGS = {"1", "true", "yes", "y", "on", "enabled"}
FALSE_STRINGS = {"0", "false", "no", "n", "off", "disabled", ""}

# OpenAI-style sampling / request fields we forward to TabbyAPI.
PASSTHROUGH_FIELDS = (
    "max_tokens",
    "temperature",
    "top_p",
    "top_k",
    "min_p",
    "stop",
    "seed",
    "enable_thinking",
    "reasoning_effort",
    "reasoning",
    "reasoning_budget_tokens",
    "template_vars",
    "chat_template_kwargs",
    "prompt_template",
    "frequency_penalty",
    "presence_penalty",
    "repetition_penalty",
    "n",
    "logprobs",
    "top_logprobs",
    "logit_bias",
    "response_format",
    "tools",
    "tool_choice",
    "user",
    "suffix",
    "echo",
    "best_of",
    "stream_options",
    "mirostat",
    "mirostat_tau",
    "mirostat_eta",
    "typical_p",
    "tfs",
    "xtc_probability",
    "xtc_threshold",
    "dry_multiplier",
    "dry_base",
    "dry_allowed_length",
    "dry_range",
    "loop_detect",
    "logprobs",
)

ALLOWED_CACHE_MODES = {"FP16", "Q8", "Q6", "Q4"}
CACHE_MODE_PAIR_RE = re.compile(r"^[2-8],[2-8]$")
HOST_ALLOWED = {"127.0.0.1", "localhost", "::1"}


class ConfigError(ValueError):
    """Invalid job input or environment."""


@dataclass
class Param:
    name: str
    type: type
    default: Any
    env: str | None = None
    min: float | None = None
    max: float | None = None
    help: str = ""


PARAMS: tuple[Param, ...] = (
    Param("model_id", str, DEFAULT_MODEL_ID, "MODEL_ID", help="Hugging Face repo id"),
    Param("revision", str, DEFAULT_MODEL_REVISION, "MODEL_REVISION", help="Pinned branch or SHA"),
    Param("max_seq_len", int, DEFAULT_MAX_SEQ_LEN, "MAX_SEQ_LEN", min=256, max=131072),
    Param("cache_size", int, DEFAULT_CACHE_SIZE, "CACHE_SIZE", min=256, max=131072),
    Param("cache_mode", str, DEFAULT_CACHE_MODE, "CACHE_MODE"),
    Param("host", str, DEFAULT_HOST, "TABBYAPI_HOST"),
    Param("port", int, DEFAULT_PORT, "TABBYAPI_PORT", min=1, max=65535),
    Param("max_tokens", int, 256, "MAX_TOKENS", min=1, max=131072),
    Param("temperature", float, None, "TEMPERATURE", min=0, max=2),
    Param("top_p", float, None, "TOP_P", min=0, max=1),
    Param("top_k", int, None, "TOP_K", min=0, max=1000),
    Param("stream", bool, False, "STREAM"),
    Param("seed", int, None, "SEED"),
    Param("dry_run", bool, False, "DRY_RUN"),
    Param("enable_thinking", bool, False, "ENABLE_THINKING"),
    Param("request_timeout", int, 600, "REQUEST_TIMEOUT", min=5, max=3600),
)


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    s = str(value).strip().lower()
    if s in TRUE_STRINGS:
        return True
    if s in FALSE_STRINGS:
        return False
    raise ConfigError(f"expected a boolean, got {value!r}")


def _as_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"expected an integer, got {value!r}") from exc


def _as_float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"expected a number, got {value!r}") from exc


def _round_cache(n: int) -> int:
    """cache_size must be a multiple of 256 (TabbyAPI / ExLlamaV3 requirement)."""
    if n < 256:
        return 256
    rem = n % 256
    return n if rem == 0 else n + (256 - rem)


def _coerce(param: Param, value: Any) -> Any:
    if value is None or (isinstance(value, str) and value.strip() == ""):
        return None if param.default is None or param.type is not bool else param.default
    if param.type is bool:
        out = _as_bool(value)
    elif param.type is int:
        out = _as_int(value)
    elif param.type is float:
        out = _as_float(value)
    else:
        out = str(value).strip()
    if param.min is not None and out is not None and out < param.min:
        raise ConfigError(f"{param.name} must be >= {param.min}, got {out}")
    if param.max is not None and out is not None and out > param.max:
        raise ConfigError(f"{param.name} must be <= {param.max}, got {out}")
    return out


def _from_env(param: Param) -> Any:
    if not param.env:
        return None
    raw = os.environ.get(param.env)
    if raw is None or raw.strip() == "" or raw.strip().startswith("{{"):
        return None
    return _coerce(param, raw)


def _pick(input_obj: Mapping[str, Any], param: Param) -> Any:
    if param.name in input_obj and input_obj[param.name] is not None:
        return _coerce(param, input_obj[param.name])
    env_val = _from_env(param)
    if env_val is not None:
        return env_val
    return param.default


def normalize_host(host: str) -> str:
    value = (host or "").strip()
    if value in {"::1", "[::1]"}:
        value = "127.0.0.1"
    if value == "localhost":
        value = "127.0.0.1"
    if value != "127.0.0.1":
        raise ConfigError(
            f"TABBYAPI_HOST must be loopback 127.0.0.1 (got {host!r}). "
            "The TabbyAPI port is not published outside the container."
        )
    return "127.0.0.1"


def normalize_cache_mode(mode: str | None) -> str:
    if not mode:
        return DEFAULT_CACHE_MODE
    text = str(mode).strip()
    upper = text.upper()
    if upper in ALLOWED_CACHE_MODES:
        return upper
    if CACHE_MODE_PAIR_RE.match(text.replace(" ", "")):
        return text.replace(" ", "")
    raise ConfigError(
        f"cache_mode must be one of {sorted(ALLOWED_CACHE_MODES)} or k_bits,v_bits "
        f"(integers 2-8), got {mode!r}"
    )


@dataclass
class WorkerConfig:
    values: dict[str, Any]
    messages: list[dict[str, Any]] | None = None
    prompt: str | None = None
    stop: Any = None
    passthrough: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    @property
    def model_id(self) -> str:
        return self.values["model_id"]

    @property
    def revision(self) -> str:
        return self.values["revision"]

    @property
    def max_seq_len(self) -> int:
        return int(self.values["max_seq_len"])

    @property
    def cache_size(self) -> int:
        return int(self.values["cache_size"])

    @property
    def cache_mode(self) -> str:
        return str(self.values["cache_mode"])

    @property
    def host(self) -> str:
        return str(self.values["host"])

    @property
    def port(self) -> int:
        return int(self.values["port"])

    @property
    def stream(self) -> bool:
        return bool(self.values["stream"])

    @property
    def dry_run(self) -> bool:
        return bool(self.values["dry_run"])

    @property
    def request_timeout(self) -> int:
        return int(self.values["request_timeout"])

    @property
    def kind(self) -> str:
        return "chat" if self.messages else "completion"

    def public_dict(self) -> dict[str, Any]:
        """Metadata safe to return in a job result (no secrets, no prompts)."""
        return {
            "model_id": self.model_id,
            "revision": self.revision,
            "max_seq_len": self.max_seq_len,
            "cache_size": self.cache_size,
            "cache_mode": self.cache_mode,
            "host": self.host,
            "port": self.port,
            "stream": self.stream,
            "enable_thinking": bool(self.values.get("enable_thinking")),
            "kind": self.kind,
        }


def resolve_config(input_obj: Mapping[str, Any] | None) -> WorkerConfig:
    raw = dict(input_obj or {})
    forbidden = find_forbidden_input_keys(raw)
    if forbidden:
        raise ConfigError(
            "tokens and API keys are not allowed in the job input "
            f"(found: {', '.join(forbidden)}). Put HF_TOKEN in a Runpod secret."
        )
    # Also reject unusual casings / aliases that slipped past the recursive scan.
    for key in list(raw):
        if str(key).strip().lower() in FORBIDDEN_INPUT_KEYS:
            raise ConfigError(
                f"tokens and API keys are not allowed in the job input (found: {key})"
            )

    values: dict[str, Any] = {}
    for param in PARAMS:
        values[param.name] = _pick(raw, param)

    values["host"] = normalize_host(values.get("host") or DEFAULT_HOST)
    values["cache_mode"] = normalize_cache_mode(values.get("cache_mode"))

    # Always materialise context limits; never leave them unset.
    max_seq_len = values.get("max_seq_len") or DEFAULT_MAX_SEQ_LEN
    cache_size = values.get("cache_size") or DEFAULT_CACHE_SIZE
    max_seq_len = int(max_seq_len)
    cache_size = int(cache_size)
    warnings: list[str] = []
    rounded = _round_cache(cache_size)
    if rounded != cache_size:
        warnings.append(f"cache_size {cache_size} rounded up to {rounded} (multiple of 256)")
        cache_size = rounded
    if max_seq_len > cache_size:
        cache_size = _round_cache(max_seq_len)
        warnings.append(
            f"cache_size raised to {cache_size} so it covers max_seq_len={max_seq_len}"
        )
    values["max_seq_len"] = max_seq_len
    values["cache_size"] = cache_size

    model_id = (values.get("model_id") or DEFAULT_MODEL_ID).strip()
    values["model_id"] = model_id
    revision_in_input = "revision" in raw and raw.get("revision") not in (None, "")
    revision_in_env = bool((os.environ.get("MODEL_REVISION") or "").strip()) and not (
        (os.environ.get("MODEL_REVISION") or "").strip().startswith("{{")
    )
    if revision_in_input or revision_in_env:
        revision = values.get("revision")
    elif model_id.lower() == DEFAULT_MODEL_ID.lower():
        revision = DEFAULT_MODEL_REVISION
    else:
        revision = None
    values["revision"] = resolve_revision(model_id, revision)
    warnings.extend(model_warnings(model_id))

    messages = raw.get("messages")
    prompt = raw.get("prompt")
    if messages is not None and not isinstance(messages, list):
        raise ConfigError("messages must be a list of {role, content} objects")
    if messages is not None:
        if not messages:
            raise ConfigError("messages must not be empty")
        for i, msg in enumerate(messages):
            if not isinstance(msg, dict) or "role" not in msg or "content" not in msg:
                raise ConfigError(f"messages[{i}] must have role and content")
    if prompt is not None and not isinstance(prompt, (str, list)):
        raise ConfigError("prompt must be a string or a list of strings")
    if not messages and (prompt is None or prompt == "" or prompt == []):
        if not values.get("dry_run"):
            raise ConfigError("provide messages (chat) or prompt (completion)")

    passthrough: dict[str, Any] = {}
    for name in PASSTHROUGH_FIELDS:
        if name in raw and raw[name] is not None:
            passthrough[name] = raw[name]
    # Defaults from env/config when the request omitted them.
    for name in ("max_tokens", "temperature", "top_p", "top_k", "seed", "enable_thinking"):
        if name not in passthrough and values.get(name) is not None:
            passthrough[name] = values[name]

    return WorkerConfig(
        values=values,
        messages=messages,
        prompt=None if prompt is None else prompt,
        stop=raw.get("stop"),
        passthrough=passthrough,
        warnings=warnings,
    )
