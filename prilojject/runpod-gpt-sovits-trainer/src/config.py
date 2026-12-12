"""Input schema for the GPT-SoVITS voice-cloning trainer.

Every parameter comes from (highest priority first):

1. the job ``input`` object,
2. an environment variable (what the Runpod Hub deploy form sets),
3. the preset defaults,
4. the built-in default (including official epoch defaults for the chosen version).

Dependency-free so it can be unit-tested and used for a dry run without a GPU.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Any, Mapping

HF_REPO_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*$")
URL_RE = re.compile(r"^https?://\S+$")
RUN_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
SPEAKER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")

TRUE_STRINGS = {"1", "true", "yes", "y", "on", "enabled"}
FALSE_STRINGS = {"0", "false", "no", "n", "off", "disabled", ""}

# Must: v2ProPlus (default), v2Pro, v5turbo. Should: v4.
MUST_VERSIONS = ("v2ProPlus", "v2Pro", "v5turbo")
SHOULD_VERSIONS = ("v4",)
SUPPORTED_VERSIONS = MUST_VERSIONS + SHOULD_VERSIONS
# Official versions that this worker does not train in v1.
OUT_OF_SCOPE_VERSIONS = ("v1", "v2", "v3", "v5dev")
ALL_KNOWN_VERSIONS = SUPPORTED_VERSIONS + OUT_OF_SCOPE_VERSIONS

# Official WebUI: v3/v4/v5* use the LoRA SoVITS trainer; v2Pro* use full s2_train.
LORA_SOVITS_VERSIONS = frozenset({"v3", "v4", "v5dev", "v5turbo"})
V2PRO_VERSIONS = frozenset({"v2Pro", "v2ProPlus"})

LANGUAGES = ("en", "zh", "ja", "ko", "yue")
TRAIN_STAGES = ("both", "sovits", "gpt")

# Official WebUI defaults / caps (set_default in webui.py on the pinned SHA).
SOVITS_EPOCH_DEFAULT_V2 = 8
SOVITS_EPOCH_DEFAULT_LORA = 2
SOVITS_EPOCH_MAX_V2 = 25
SOVITS_EPOCH_MAX_LORA = 16
GPT_EPOCH_DEFAULT = 15
GPT_EPOCH_MAX = 50
LORA_RANK_DEFAULT = 32
LORA_RANK_CHOICES = (16, 32, 64, 128)

PRESETS: dict[str, dict[str, Any]] = {
    "v2proplus": {"version": "v2ProPlus"},
    "v5turbo": {"version": "v5turbo"},
    "quick": {"version": "v2ProPlus", "sovits_epochs": 1, "gpt_epochs": 1},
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
    Param("version", str, "v2ProPlus", "VERSION", choices=ALL_KNOWN_VERSIONS,
          help="v2ProPlus is the default (full fine-tune, 24 GB, public weights). "
               "Also v2Pro and v5turbo (LoRA). v4 is supported."),
    Param("dataset_url", str, "", "DATASET_URL",
          help="https URL to a .zip / .tar(.gz) of wav/flac/mp3 clips with a .list file "
               "or same-name .txt captions."),
    Param("language", str, "en", "LANGUAGE", choices=LANGUAGES,
          help="Language of the training captions: zh, ja, en, ko, yue. Inference can be cross-lingual."),
    Param("speaker_name", str, "speaker", "SPEAKER_NAME",
          help="Speaker id written into the official .list file, e.g. 'zxowl'."),
    Param("train_stages", str, "both", "TRAIN_STAGES", choices=TRAIN_STAGES,
          help="both (default) = SoVITS then GPT, as in the official WebUI. Or only one stage."),
    Param("preset", str, "v2proplus", "PRESET", choices=tuple(PRESETS),
          help="Named defaults. v2proplus / v5turbo set the version; quick is a 1+1 epoch smoke test."),
    Param("sovits_epochs", int, None, "SOVITS_EPOCHS", min=1, max=SOVITS_EPOCH_MAX_V2,
          help="Official default is 8 for v2Pro*, 2 for v4/v5turbo. Smoke tests use 1."),
    Param("gpt_epochs", int, None, "GPT_EPOCHS", min=1, max=GPT_EPOCH_MAX,
          help="Official default is 15. Smoke tests use 1."),
    Param("batch_size", int, 0, "BATCH_SIZE", min=0, max=32,
          help="Per-GPU batch size. 0 = official auto (VRAM-based), capped by the number of clips."),
    Param("lora_rank", int, LORA_RANK_DEFAULT, "LORA_RANK", choices=LORA_RANK_CHOICES,
          help="SoVITS LoRA rank for v4 / v5turbo. Ignored for v2Pro*."),
    Param("asr", bool, False, "ASR",
          help="Optional automatic captions. v1 expects captions already in the zip; leave this false."),
    Param("num_samples", int, 0, "NUM_SAMPLES", min=0, max=4,
          help="Optional inference samples after training (0 = skip). Expensive; smoke tests use 0."),
    Param("sample_text", str, "", "SAMPLE_TEXT",
          help="Text to synthesise when num_samples > 0. Default: a short phrase in the dataset language."),
    Param("output_name", str, "", "OUTPUT_NAME", help="Base name for the saved weights (default: speaker + version)."),
    Param("run_name", str, "", "RUN_NAME", help="Folder name for outputs. Default: the Runpod job id."),
    Param("hf_repo_id", str, "", "HF_OUTPUT_REPO", help="Upload weights + model card here (needs HF_TOKEN with write)."),
    Param("hf_private", bool, True, "HF_PRIVATE"),
    Param("upload_url", str, "", None, help="Presigned HTTP PUT URL for the SoVITS .pth file."),
    Param("upload_to_bucket", bool, True, "UPLOAD_TO_BUCKET",
          help="If BUCKET_* env vars are set, upload the weights and return URLs."),
    Param("return_sample_base64", bool, False, "RETURN_SAMPLE_BASE64",
          help="Include a short sample wav as base64 in the job output (only if num_samples > 0)."),
    Param("seed", int, 1234, "SEED", min=0),
    Param("dry_run", bool, False, "DRY_RUN",
          help="Download + validate the dataset, check that pretrained weights are reachable. No GPU work."),
]

PARAM_BY_NAME = {p.name: p for p in PARAMS}

ALIASES = {
    "dataset": "dataset_url",
    "zip_url": "dataset_url",
    "lang": "language",
    "speaker": "speaker_name",
    "spk": "speaker_name",
    "stages": "train_stages",
    "output_repo": "hf_repo_id",
    "presigned_url": "upload_url",
    "return_samples_base64": "return_sample_base64",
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

    @property
    def is_lora_sovits(self) -> bool:
        return self.values["version"] in LORA_SOVITS_VERSIONS

    @property
    def needs_sv(self) -> bool:
        return self.values["version"] in V2PRO_VERSIONS

    @property
    def sovits_epoch_max(self) -> int:
        return SOVITS_EPOCH_MAX_LORA if self.is_lora_sovits else SOVITS_EPOCH_MAX_V2

    def public_dict(self) -> dict[str, Any]:
        out = dict(self.values)
        if out.get("upload_url"):
            out["upload_url"] = "<presigned url>"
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
    if t is str:
        if not isinstance(raw, (str, int, float)) or isinstance(raw, bool):
            raise ValueError(f"{param.name}: expected string")
        return str(raw).strip()
    raise TypeError(t)  # pragma: no cover


def resolve_config(job_input: Mapping[str, Any] | None,
                   env: Mapping[str, str] | None = None) -> ResolvedConfig:
    env = os.environ if env is None else env
    job_input = dict(job_input or {})
    errors: list[str] = []
    warnings: list[str] = []

    for alias, canonical in ALIASES.items():
        if alias in job_input:
            if canonical in job_input:
                errors.append(f"both '{alias}' and '{canonical}' given")
            else:
                job_input[canonical] = job_input.pop(alias)

    for secret_like in ("hf_token", "HF_TOKEN", "token", "aws_secret_access_key", "secret_key"):
        if secret_like in job_input:
            errors.append("do not send tokens/keys in the job input; set HF_TOKEN / BUCKET_* as Runpod secrets")
            job_input.pop(secret_like, None)

    unknown = sorted(k for k in job_input if k not in PARAM_BY_NAME)
    if unknown:
        errors.append(f"unknown input field(s): {', '.join(unknown)}")

    values: dict[str, Any] = {}
    sources: dict[str, str] = {}
    for p in PARAMS:
        raw, src = None, "default"
        if p.name in job_input and job_input[p.name] is not None:
            raw, src = job_input[p.name], "input"
        elif p.env and env.get(p.env) not in (None, ""):
            raw, src = env.get(p.env), "env"
        val = p.default
        if src != "default":
            try:
                val = _coerce(p, raw)
            except ValueError as exc:
                errors.append(str(exc))
        values[p.name], sources[p.name] = val, src

    preset = PRESETS.get(values["preset"])
    if preset is None:
        errors.append(f"preset: must be one of {list(PRESETS)}, got {values['preset']!r}")
        preset = PRESETS["v2proplus"]
    for k, v in preset.items():
        if values.get(k) is None or (k in ("version",) and sources.get(k) == "default"):
            # Apply preset version only when the user did not set version.
            if k == "version" and sources.get("version") != "default":
                continue
            if values.get(k) is None:
                values[k], sources[k] = v, "preset"
            elif k == "version" and sources.get("version") == "default":
                values[k], sources[k] = v, "preset"

    # Official epoch defaults depend on the *final* version, not the default preset.
    if values["sovits_epochs"] is None:
        values["sovits_epochs"] = (
            SOVITS_EPOCH_DEFAULT_LORA if values["version"] in LORA_SOVITS_VERSIONS
            else SOVITS_EPOCH_DEFAULT_V2
        )
        sources["sovits_epochs"] = "version-default"
    if values["gpt_epochs"] is None:
        values["gpt_epochs"] = GPT_EPOCH_DEFAULT
        sources["gpt_epochs"] = "version-default"

    for p in PARAMS:
        val = values[p.name]
        if val is None:
            continue
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            if p.min is not None and val < p.min:
                errors.append(f"{p.name}: must be >= {p.min}, got {val}")
            if p.max is not None and val > p.max:
                errors.append(f"{p.name}: must be <= {p.max}, got {val}")
        if p.choices and val not in p.choices:
            errors.append(f"{p.name}: must be one of {list(p.choices)}, got {val!r}")

    version = values["version"]
    if version in OUT_OF_SCOPE_VERSIONS:
        errors.append(
            f"version {version!r} is not in this worker's v1 "
            f"(supported: {', '.join(SUPPORTED_VERSIONS)}; "
            "v1/v2/v3 and v5dev are out of scope)"
        )

    max_sovits = SOVITS_EPOCH_MAX_LORA if version in LORA_SOVITS_VERSIONS else SOVITS_EPOCH_MAX_V2
    if isinstance(values["sovits_epochs"], int) and values["sovits_epochs"] > max_sovits:
        errors.append(
            f"sovits_epochs: official cap for {version} is {max_sovits} "
            f"(over-training v4/v5 in particular hurts the voice)"
        )
    if version in LORA_SOVITS_VERSIONS and isinstance(values["sovits_epochs"], int) and values["sovits_epochs"] > 8:
        warnings.append(
            f"{version} SoVITS is usually trained for 2 epochs (official max 16); "
            "more than ~8 often degrades the voice"
        )

    url = values["dataset_url"]
    if not url:
        errors.append("dataset: set 'dataset_url' (zip of audio clips + .list or same-name .txt captions)")
    elif not URL_RE.match(url):
        errors.append("dataset_url: expected an http(s) URL")

    spk = values["speaker_name"]
    if not spk or not SPEAKER_RE.match(spk):
        errors.append("speaker_name: letters, digits, '.', '_' or '-' (max 64 chars)")

    if values["asr"]:
        errors.append(
            "asr=true is not enabled in this worker's v1; put captions in the zip "
            "(.list or same-name .txt) instead of running Whisper/FunASR"
        )

    if values["hf_repo_id"] and not HF_REPO_RE.match(values["hf_repo_id"]):
        errors.append("hf_repo_id: expected 'owner/name'")
    if values["upload_url"] and not values["upload_url"].startswith("https://"):
        errors.append("upload_url: expected an https presigned PUT URL")
    if values["run_name"] and not RUN_NAME_RE.match(values["run_name"]):
        errors.append("run_name: letters, digits, '.', '_' or '-' (max 100 chars)")
    if values["output_name"] and not RUN_NAME_RE.match(values["output_name"]):
        errors.append("output_name: letters, digits, '.', '_' or '-' (max 100 chars)")
    if values["sample_text"] and len(values["sample_text"]) > 1000:
        errors.append("sample_text: max 1000 characters")

    has_token = bool((env.get("HF_TOKEN") or env.get("HUGGING_FACE_HUB_TOKEN") or "").strip()
                     and not (env.get("HF_TOKEN") or "").startswith("{{"))
    if values["hf_repo_id"] and not has_token:
        msg = "hf_repo_id is set but HF_TOKEN is not; add HF_TOKEN (write access) as a Runpod secret"
        (warnings if values["dry_run"] else errors).append(msg)

    if errors:
        raise ConfigError(errors)
    return ResolvedConfig(values=values, sources=sources, warnings=warnings)
