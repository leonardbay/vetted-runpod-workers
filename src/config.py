"""Input schema for the headless FramePack image-to-video worker.

Every parameter comes from (highest priority first):

1. the job ``input`` object,
2. an environment variable (what the Runpod Hub deploy form sets),
3. the built-in default.

Dependency-free so it can be unit-tested without a GPU or model weights.
Tokens must never arrive in the job input.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Any, Mapping

from .paths import (
    AUX_DTYPE,
    DEFAULT_LATENT_WINDOW_SIZE,
    F1_TRANSFORMER_ID,
    F1_TRANSFORMER_REVISION,
    HUNYUAN_ID,
    HUNYUAN_REVISION,
    ORIGINAL_TRANSFORMER_ID,
    ORIGINAL_TRANSFORMER_REVISION,
    SIGLIP_ID,
    SIGLIP_REVISION,
    TRANSFORMER_DTYPE,
    VARIANT_F1,
    VARIANT_ORIGINAL,
)

HF_REPO_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*$")
URL_RE = re.compile(r"^https?://\S+$")
RUN_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")

TRUE_STRINGS = {"1", "true", "yes", "y", "on", "enabled"}
FALSE_STRINGS = {"0", "false", "no", "n", "off", "disabled", ""}

VARIANT_ALIASES = {
    "f1": VARIANT_F1,
    "framepack-f1": VARIANT_F1,
    "framepack_f1": VARIANT_F1,
    "default": VARIANT_F1,
    "original": VARIANT_ORIGINAL,
    "inverted": VARIANT_ORIGINAL,
    "invert": VARIANT_ORIGINAL,
    "legacy": VARIANT_ORIGINAL,
    "i2v": VARIANT_ORIGINAL,
}

DEFAULT_PROMPT = "The camera slowly moves forward, light clouds drift across the sky."
BANNED_INPUT_KEYS = {
    "hf_token", "token", "authorization", "api_key", "secret", "password",
    "aws_secret_access_key", "bucket_secret_access_key", "huggingface_hub_token",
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
          help="https URL of the start image (required for generate). A .zip with one image is also accepted."),
    Param("image_zip_url", str, "", "IMAGE_ZIP_URL",
          help="Optional https URL of a zip containing a single start image."),
    Param("prompt", str, DEFAULT_PROMPT, "PROMPT",
          help="Short motion-focused prompt."),
    Param("n_prompt", str, "", "N_PROMPT",
          help="Negative prompt. Unused when cfg is 1.0 (the official default)."),
    Param("variant", str, VARIANT_F1, "VARIANT",
          help="f1 (default, FramePack-F1) or original (inverted I2V)."),
    Param("model_revision", str, "", "MODEL_REVISION",
          help="Optional override of the pinned transformer revision for the chosen variant."),
    Param("total_second_length", float, 5.0, "TOTAL_SECOND_LENGTH", min=1.0, max=60.0,
          help="Target length in seconds. Default 5 (GUI). Smoke tests use 1. v1 is intended for 1–10 s."),
    Param("steps", int, 25, "STEPS", min=1, max=100,
          help="Denoising steps. Official default is 25; the author recommends leaving this unchanged."),
    Param("use_teacache", bool, True, "USE_TEACACHE",
          help="Official GUI default is on (cheaper). TeaCache is not lossless; turn off for quality."),
    Param("seed", int, 31337, "SEED", min=0,
          help="Official GUI default seed."),
    Param("gs", float, 10.0, "GS", min=0.0, max=32.0,
          help="Distilled guidance scale (official default 10.0)."),
    Param("cfg", float, 1.0, "CFG", min=0.0, max=32.0,
          help="Real CFG. Official GUI hides this at 1.0."),
    Param("rs", float, 0.0, "RS", min=0.0, max=1.0,
          help="CFG re-scale. Official GUI hides this at 0.0."),
    Param("latent_window_size", int, DEFAULT_LATENT_WINDOW_SIZE, "LATENT_WINDOW_SIZE", min=1, max=16,
          help="Official hidden slider, default 9. Do not change it."),
    Param("gpu_memory_preservation", float, 6.0, "GPU_MEMORY_PRESERVATION", min=6.0, max=128.0,
          help="GB reserved during low-VRAM transformer moves (official default 6)."),
    Param("mp4_crf", int, 16, "MP4_CRF", min=0, max=100,
          help="MP4 compression. Official default 16. 0 is uncompressed."),
    Param("hf_repo_id", str, "", "HF_OUTPUT_REPO",
          help="Optional user/repo to upload the MP4. Needs HF_TOKEN with write access."),
    Param("hf_private", bool, True, "HF_PRIVATE"),
    Param("upload_url", str, "", None, help="Presigned HTTP PUT URL for the MP4."),
    Param("upload_to_bucket", bool, True, "UPLOAD_TO_BUCKET",
          help="If BUCKET_* env vars are set, upload the MP4 and return a URL."),
    Param("return_video_in_response", bool, True, "RETURN_VIDEO_IN_RESPONSE",
          help="Include a base64 MP4 in the job output. Default true for short clips; disable for long videos."),
    Param("run_name", str, "", "RUN_NAME",
          help="Folder name for outputs. Default: the Runpod job id."),
    Param("dry_run", bool, False, "DRY_RUN",
          help="Validate input and optionally fetch the start image. No weight download, no GPU work."),
    Param("job_timeout_seconds", int, 0, "JOB_TIMEOUT_SECONDS", min=0, max=86400,
          help="Advisory watchdog in seconds (0 = off). Keep below the endpoint execution timeout."),
]

PARAM_BY_NAME = {p.name: p for p in PARAMS}

ALIASES = {
    "image": "image_url",
    "url": "image_url",
    "zip_url": "image_zip_url",
    "dataset_url": "image_zip_url",
    "seconds": "total_second_length",
    "duration": "total_second_length",
    "length": "total_second_length",
    "teacache": "use_teacache",
    "use_tea_cache": "use_teacache",
    "guidance": "gs",
    "distilled_guidance_scale": "gs",
    "crf": "mp4_crf",
    "output_repo": "hf_repo_id",
    "presigned_url": "upload_url",
    "negative_prompt": "n_prompt",
    "revision": "model_revision",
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

    def __getattr__(self, item: str) -> Any:
        try:
            return self.values[item]
        except KeyError as exc:  # pragma: no cover
            raise AttributeError(item) from exc

    def transformer_id(self) -> str:
        return F1_TRANSFORMER_ID if self.variant == VARIANT_F1 else ORIGINAL_TRANSFORMER_ID

    def transformer_revision(self) -> str:
        if self.model_revision:
            return self.model_revision
        if self.variant == VARIANT_F1:
            return F1_TRANSFORMER_REVISION
        return ORIGINAL_TRANSFORMER_REVISION

    def public_dict(self) -> dict[str, Any]:
        out = {
            "variant": self.variant,
            "transformer_id": self.transformer_id(),
            "transformer_revision": self.transformer_revision(),
            "transformer_dtype": TRANSFORMER_DTYPE,
            "aux_dtype": AUX_DTYPE,
            "hunyuan_id": HUNYUAN_ID,
            "hunyuan_revision": HUNYUAN_REVISION,
            "siglip_id": SIGLIP_ID,
            "siglip_revision": SIGLIP_REVISION,
            "prompt": self.prompt,
            "total_second_length": self.total_second_length,
            "steps": self.steps,
            "use_teacache": self.use_teacache,
            "seed": self.seed,
            "gs": self.gs,
            "cfg": self.cfg,
            "rs": self.rs,
            "latent_window_size": self.latent_window_size,
            "gpu_memory_preservation": self.gpu_memory_preservation,
            "mp4_crf": self.mp4_crf,
            "run_name": self.run_name,
            "return_video_in_response": self.return_video_in_response,
            "hf_repo_id": self.hf_repo_id or None,
            "upload_url": "<presigned url>" if self.upload_url else "",
            "dry_run": self.dry_run,
        }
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


def normalize_variant(raw: str) -> str:
    key = str(raw).strip().lower().replace(" ", "_")
    if key not in VARIANT_ALIASES:
        raise ValueError(f"variant: expected 'f1' or 'original', got {raw!r}")
    return VARIANT_ALIASES[key]


def latent_sections(seconds: float, latent_window_size: int = DEFAULT_LATENT_WINDOW_SIZE) -> int:
    """Official formula from worker(): max(round(seconds * 30 / (window * 4)), 1)."""
    return int(max(round((seconds * 30) / (latent_window_size * 4)), 1))


def resolve_config(job_input: Mapping[str, Any] | None,
                   env: Mapping[str, str] | None = None) -> ResolvedConfig:
    env = dict(os.environ if env is None else env)
    raw_in = dict(job_input or {})
    errors: list[str] = []
    warnings: list[str] = []
    values: dict[str, Any] = {}
    sources: dict[str, str] = {}

    normalized_input: dict[str, Any] = {}
    for key, val in raw_in.items():
        name = ALIASES.get(key, key)
        if name in normalized_input and name != key:
            warnings.append(f"alias {key} ignored; {name} already set")
            continue
        normalized_input[name] = val

    for param in PARAMS:
        raw = None
        source = "default"
        if param.name in normalized_input and normalized_input[param.name] is not None and normalized_input[param.name] != "":
            raw = normalized_input[param.name]
            source = "input"
        elif param.env and env.get(param.env) not in (None, ""):
            raw = env[param.env]
            source = "env"
        else:
            raw = param.default
            source = "default"

        try:
            val = _coerce(param, raw)
            if param.name == "variant":
                val = normalize_variant(val)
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

    for banned in BANNED_INPUT_KEYS:
        if banned in {k.lower() for k in raw_in}:
            errors.append("secrets must not be sent in the job input; use Runpod secrets / env")
            break

    if not values.get("image_url") and not values.get("image_zip_url") and not values.get("dry_run"):
        errors.append("image_url is required")
    if values.get("image_url") and not URL_RE.match(values["image_url"]):
        errors.append("image_url must be an http(s) URL")
    if values.get("image_zip_url") and not URL_RE.match(values["image_zip_url"]):
        errors.append("image_zip_url must be an http(s) URL")
    if values.get("upload_url") and not URL_RE.match(values["upload_url"]):
        errors.append("upload_url must be an http(s) URL")
    if values.get("hf_repo_id") and not HF_REPO_RE.match(values["hf_repo_id"]):
        errors.append("hf_repo_id must look like 'user/repo'")
    if values.get("run_name") and not RUN_NAME_RE.match(values["run_name"]):
        errors.append("run_name may only contain letters, digits, '.', '_' and '-'")
    if not (values.get("prompt") or "").strip() and not values.get("dry_run"):
        errors.append("prompt is required")

    if errors:
        raise ConfigError(errors)

    if values["latent_window_size"] != DEFAULT_LATENT_WINDOW_SIZE:
        warnings.append(
            f"latent_window_size={values['latent_window_size']} differs from the official hidden default "
            f"{DEFAULT_LATENT_WINDOW_SIZE}; the author recommends leaving it unchanged"
        )
    if values["total_second_length"] > 10:
        warnings.append(
            f"total_second_length={values['total_second_length']} is above the 1–10 s range intended for v1; "
            "long clips are expensive and are not the smoke-test path"
        )
    if values["use_teacache"]:
        warnings.append(
            "TeaCache is enabled (official GUI default). It is not lossless; set use_teacache=false for higher quality"
        )
    if values["return_video_in_response"] and values["total_second_length"] > 5:
        warnings.append(
            "return_video_in_response is true for a clip longer than 5 s; the base64 payload may be large. "
            "Prefer a volume, upload_url, or HF upload for long videos"
        )
    if not values["use_teacache"] and sources.get("use_teacache") == "default":
        pass

    return ResolvedConfig(values=values, sources=sources, warnings=warnings)
