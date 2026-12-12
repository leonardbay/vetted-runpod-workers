import os

import pytest

from src.config import ConfigError, latent_sections, normalize_variant, resolve_config
from src.paths import (
    F1_TRANSFORMER_ID,
    F1_TRANSFORMER_REVISION,
    ORIGINAL_TRANSFORMER_ID,
    ORIGINAL_TRANSFORMER_REVISION,
    VARIANT_F1,
    VARIANT_ORIGINAL,
)


CLEAN_ENV = {
    k: v for k, v in os.environ.items()
    if k not in {
        "IMAGE_URL", "PROMPT", "VARIANT", "MODEL_REVISION", "TOTAL_SECOND_LENGTH",
        "STEPS", "USE_TEACACHE", "HF_OUTPUT_REPO", "HF_TOKEN", "JOB_TIMEOUT_SECONDS",
        "IMAGE_ZIP_URL", "N_PROMPT", "SEED",
    }
}


def _cfg(job, env=None):
    merged = dict(CLEAN_ENV)
    if env:
        merged.update(env)
    return resolve_config(job, env=merged)


def test_defaults_are_official_f1():
    cfg = _cfg({"image_url": "https://example.com/a.jpg"})
    assert cfg.variant == VARIANT_F1
    assert cfg.transformer_id() == F1_TRANSFORMER_ID
    assert cfg.transformer_revision() == F1_TRANSFORMER_REVISION
    assert cfg.total_second_length == 5.0
    assert cfg.steps == 25
    assert cfg.use_teacache is True
    assert cfg.seed == 31337
    assert cfg.gs == 10.0
    assert cfg.cfg == 1.0
    assert cfg.rs == 0.0
    assert cfg.latent_window_size == 9
    assert cfg.gpu_memory_preservation == 6.0
    assert cfg.mp4_crf == 16
    assert cfg.public_dict()["transformer_dtype"] == "bfloat16"
    assert cfg.public_dict()["aux_dtype"] == "float16"


def test_input_overrides_env_overrides_defaults():
    cfg = _cfg(
        {"image_url": "https://example.com/a.jpg", "steps": 30, "total_second_length": 1},
        env={"STEPS": "20", "TOTAL_SECOND_LENGTH": "8", "PROMPT": "from-env"},
    )
    assert cfg.steps == 30
    assert cfg.total_second_length == 1.0
    assert cfg.prompt == "from-env"
    assert cfg.sources["steps"] == "input"
    assert cfg.sources["total_second_length"] == "input"
    assert cfg.sources["prompt"] == "env"


def test_variant_original_selects_inverted_weights():
    cfg = _cfg({"image_url": "https://example.com/a.jpg", "variant": "inverted"})
    assert cfg.variant == VARIANT_ORIGINAL
    assert cfg.transformer_id() == ORIGINAL_TRANSFORMER_ID
    assert cfg.transformer_revision() == ORIGINAL_TRANSFORMER_REVISION


def test_variant_aliases():
    assert normalize_variant("F1") == VARIANT_F1
    assert normalize_variant("framepack-f1") == VARIANT_F1
    assert normalize_variant("original") == VARIANT_ORIGINAL
    assert normalize_variant("legacy") == VARIANT_ORIGINAL
    with pytest.raises(ValueError):
        normalize_variant("p1")
    with pytest.raises(ValueError):
        normalize_variant("t2v")


def test_latent_sections_formula():
    # Official: max(round(seconds * 30 / (9 * 4)), 1)
    assert latent_sections(1) == 1
    assert latent_sections(5) == 4
    assert latent_sections(0.1) == 1


def test_missing_image_url_rejected():
    with pytest.raises(ConfigError, match="image_url is required"):
        _cfg({"prompt": "hello"})


def test_secrets_in_input_rejected():
    with pytest.raises(ConfigError, match="secrets must not"):
        _cfg({"image_url": "https://example.com/a.jpg", "hf_token": "hf_secret_should_not_be_here"})
    with pytest.raises(ConfigError, match="secrets must not"):
        _cfg({"image_url": "https://example.com/a.jpg", "api_key": "abc"})


def test_public_dict_redacts_upload_url():
    cfg = _cfg({
        "image_url": "https://example.com/a.jpg",
        "upload_url": "https://example.com/presigned?signature=sekrit",
    })
    public = cfg.public_dict()
    assert public["upload_url"] == "<presigned url>"
    assert "sekrit" not in str(public)
    assert "hf_token" not in public


def test_model_revision_override():
    cfg = _cfg({
        "image_url": "https://example.com/a.jpg",
        "model_revision": "abc123def4567890abc123def4567890abc123de",
    })
    assert cfg.transformer_revision() == "abc123def4567890abc123def4567890abc123de"


def test_teacache_warning_and_long_clip_warning():
    cfg = _cfg({"image_url": "https://example.com/a.jpg", "total_second_length": 20})
    assert any("TeaCache" in w for w in cfg.warnings)
    assert any("1–10" in w or "1-10" in w for w in cfg.warnings)


def test_invalid_url_and_run_name():
    with pytest.raises(ConfigError, match="image_url must be"):
        _cfg({"image_url": "ftp://x"})
    with pytest.raises(ConfigError, match="run_name"):
        _cfg({"image_url": "https://example.com/a.jpg", "run_name": "bad name with spaces"})
