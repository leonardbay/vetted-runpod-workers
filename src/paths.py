"""Cache, volume and pinned-revision locations for the FramePack worker."""

from __future__ import annotations

import os

NETWORK_VOLUME = "/runpod-volume"
FRAMEPACK_DIR = os.environ.get("FRAMEPACK_DIR", "/opt/framepack")
FRAMEPACK_SHA = "97fe5dbe06ac1f337ece08935b1076a35eefeeb9"

# Default variant is official FramePack-F1 (forward-only, anti-drifting).
VARIANT_F1 = "f1"
VARIANT_ORIGINAL = "original"

F1_TRANSFORMER_ID = "lllyasviel/FramePack_F1_I2V_HY_20250503"
F1_TRANSFORMER_REVISION = "ab239828e0b384fed75580f186f078717d4020f7"

ORIGINAL_TRANSFORMER_ID = "lllyasviel/FramePackI2V_HY"
ORIGINAL_TRANSFORMER_REVISION = "86cef4396041b6002c957852daac4c91aaa47c79"

HUNYUAN_ID = "hunyuanvideo-community/HunyuanVideo"
HUNYUAN_REVISION = "e8c2aaa66fe3742a32c11a6766aecbf07c56e773"
# Official worker only uses these subfolders. The unused Hunyuan transformer
# is ~24 GiB and must not be downloaded.
HUNYUAN_ALLOW_PATTERNS = (
    "text_encoder/*",
    "text_encoder_2/*",
    "tokenizer/*",
    "tokenizer_2/*",
    "vae/*",
    "model_index.json",
)
HUNYUAN_IGNORE_PATTERNS = (
    "transformer/*",
    "transformer/**",
)

SIGLIP_ID = "lllyasviel/flux_redux_bfl"
SIGLIP_REVISION = "45b801affc54ff2af4e5daf1b282e0921901db87"
# Official code loads only SigLIP Vision + preprocessor. Do not download the
# gated FLUX.1-Redux image_embedder (~0.12 GiB).
SIGLIP_ALLOW_PATTERNS = (
    "feature_extractor/*",
    "image_encoder/*",
)
SIGLIP_IGNORE_PATTERNS = (
    "image_embedder/*",
    "image_embedder/**",
)

# Approximate useful F1 footprint when unused folders are skipped (~39.9 GiB).
USEFUL_WEIGHTS_GIB = 39.9

FPS = 30
DEFAULT_LATENT_WINDOW_SIZE = 9
DEFAULT_RESOLUTION = 640
TRANSFORMER_DTYPE = "bfloat16"
AUX_DTYPE = "float16"


def has_volume() -> bool:
    return os.path.isdir(NETWORK_VOLUME) and os.access(NETWORK_VOLUME, os.W_OK)


def model_cache_dir() -> str:
    if os.environ.get("MODEL_CACHE_DIR"):
        return os.environ["MODEL_CACHE_DIR"]
    if has_volume():
        return os.path.join(NETWORK_VOLUME, "framepack", "models")
    return "/tmp/framepack/models"


def output_root() -> str:
    if os.environ.get("OUTPUT_ROOT"):
        return os.environ["OUTPUT_ROOT"]
    if has_volume():
        return os.path.join(NETWORK_VOLUME, "framepack", "runs")
    return "/tmp/framepack/runs"


def hf_home_dir() -> str:
    if os.environ.get("HF_HOME"):
        return os.environ["HF_HOME"]
    if has_volume():
        return os.path.join(NETWORK_VOLUME, "framepack", "models")
    return "/tmp/framepack/hf-home"


def configure_caches() -> None:
    home = hf_home_dir()
    os.makedirs(home, exist_ok=True)
    os.environ.setdefault("HF_HOME", home)
    os.environ.setdefault("HUGGINGFACE_HUB_CACHE", os.path.join(home, "hub"))
    os.environ.setdefault("HF_HUB_CACHE", os.path.join(home, "hub"))
    os.environ.setdefault("TRANSFORMERS_CACHE", os.path.join(home, "hub"))
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    os.makedirs(model_cache_dir(), exist_ok=True)
    os.makedirs(output_root(), exist_ok=True)
