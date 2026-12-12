"""Filesystem layout for the headless TabbyAPI worker."""

from __future__ import annotations

import os

TABBYAPI_SHA = "47281587fafbd69e50aaf77c7626f390811126b6"
EXLLAMAV3_VERSION = "1.6.7"
TORCH_VERSION = "2.9.0+cu128"

DEFAULT_MODEL_ID = "turboderp/Qwen3-8B-exl3"
DEFAULT_MODEL_REVISION = "1fd66d10f8fbdf071a0ff35842a2d1bf0df94b45"
DEFAULT_MODEL_REVISION_NAME = "4.0bpw"
DEFAULT_MAX_SEQ_LEN = 4096
DEFAULT_CACHE_SIZE = 4096
DEFAULT_CACHE_MODE = "Q8"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 5000

# ~4.849 GiB public EXL3 4.0bpw weights; not baked into the image.
DEFAULT_MODEL_GIB = 4.849

TABBY_INSTALL_DIR = os.environ.get("TABBYAPI_HOME", "/opt/tabbyAPI")
VOLUME_ROOT = "/runpod-volume"
VOLUME_MODELS = f"{VOLUME_ROOT}/tabbyapi/models"
EPHEMERAL_MODELS = "/tmp/tabbyapi/models"


def has_volume() -> bool:
    return os.path.isdir(VOLUME_ROOT)


def models_root() -> str:
    if has_volume():
        return os.environ.get("TABBYAPI_MODEL_DIR", VOLUME_MODELS)
    return os.environ.get("TABBYAPI_MODEL_DIR", EPHEMERAL_MODELS)


def tabby_home() -> str:
    return TABBY_INSTALL_DIR


def tabby_commit_file() -> str:
    return "/opt/tabbyapi.commit"


def config_path() -> str:
    return os.path.join(tabby_home(), "config.yml")
