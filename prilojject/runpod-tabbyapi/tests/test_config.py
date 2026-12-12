"""Input parsing, context limits, loopback bind, and model-revision rules."""

import os

import pytest

from src.config import ConfigError, resolve_config
from src.models import ModelError
from src.paths import (
    DEFAULT_CACHE_SIZE,
    DEFAULT_MAX_SEQ_LEN,
    DEFAULT_MODEL_ID,
    DEFAULT_MODEL_REVISION,
)
from src.tabby import render_tabby_config


SMOKE_MESSAGES = [{"role": "user", "content": "Reply with the single word pong."}]


def _job(**kwargs):
    body = {
        "messages": SMOKE_MESSAGES,
        "max_tokens": 16,
        "temperature": 0,
        "max_seq_len": 4096,
        "cache_size": 4096,
    }
    body.update(kwargs)
    return body


def test_defaults_pin_model_and_context(monkeypatch):
    for key in (
        "MODEL_ID", "MODEL_REVISION", "MAX_SEQ_LEN", "CACHE_SIZE",
        "TABBYAPI_HOST", "CACHE_MODE",
    ):
        monkeypatch.delenv(key, raising=False)
    cfg = resolve_config({"messages": SMOKE_MESSAGES})
    assert cfg.model_id == DEFAULT_MODEL_ID
    assert cfg.revision == DEFAULT_MODEL_REVISION
    assert cfg.max_seq_len == DEFAULT_MAX_SEQ_LEN
    assert cfg.cache_size == DEFAULT_CACHE_SIZE
    assert cfg.host == "127.0.0.1"
    assert cfg.kind == "chat"
    public = cfg.public_dict()
    assert public["max_seq_len"] == 4096
    assert public["cache_size"] == 4096
    assert "token" not in public and "HF_TOKEN" not in public


def test_input_overrides_env(monkeypatch):
    monkeypatch.setenv("MAX_SEQ_LEN", "8192")
    monkeypatch.setenv("CACHE_SIZE", "8192")
    cfg = resolve_config(_job(max_seq_len=4096, cache_size=4096))
    assert cfg.max_seq_len == 4096
    assert cfg.cache_size == 4096


def test_env_overrides_defaults(monkeypatch):
    monkeypatch.setenv("MAX_SEQ_LEN", "8192")
    monkeypatch.setenv("CACHE_SIZE", "8192")
    cfg = resolve_config({"messages": SMOKE_MESSAGES})
    assert cfg.max_seq_len == 8192
    assert cfg.cache_size == 8192


def test_completion_prompt():
    cfg = resolve_config({"prompt": "Hello", "max_seq_len": 4096, "cache_size": 4096})
    assert cfg.kind == "completion"
    assert cfg.prompt == "Hello"


def test_requires_messages_or_prompt():
    with pytest.raises(ConfigError, match="messages"):
        resolve_config({"max_tokens": 8})


def test_dry_run_without_messages():
    cfg = resolve_config({"dry_run": True})
    assert cfg.dry_run is True


def test_rejects_secrets_in_input():
    with pytest.raises(ConfigError, match="not allowed"):
        resolve_config(_job(hf_token="hf_secret_value_here"))
    with pytest.raises(ConfigError, match="not allowed"):
        resolve_config(_job(api_key="sk-not-a-real-key"))
    with pytest.raises(ConfigError, match="not allowed"):
        resolve_config(_job(messages=[{"role": "user", "content": "x", "api_key": "sk-nested"}]))


def test_loopback_only(monkeypatch):
    with pytest.raises(ConfigError, match="loopback"):
        resolve_config(_job(host="0.0.0.0"))
    with pytest.raises(ConfigError, match="loopback"):
        resolve_config(_job(host="1.2.3.4"))
    monkeypatch.setenv("TABBYAPI_HOST", "0.0.0.0")
    with pytest.raises(ConfigError, match="loopback"):
        resolve_config({"messages": SMOKE_MESSAGES})
    monkeypatch.setenv("TABBYAPI_HOST", "127.0.0.1")
    cfg = resolve_config({"messages": SMOKE_MESSAGES})
    assert cfg.host == "127.0.0.1"
    cfg = resolve_config(_job(host="localhost"))
    assert cfg.host == "127.0.0.1"


def test_rejects_exl2():
    with pytest.raises(ModelError, match="EXL2"):
        resolve_config(_job(model_id="someone/llama-8b-exl2", revision="main"))
    with pytest.raises(ModelError, match="EXL2"):
        resolve_config(_job(model_id="someone/llama-8b", revision="exl2-checkpoint"))


def test_rejects_empty_main_for_turboderp_exl3():
    with pytest.raises(ModelError, match="almost-empty"):
        resolve_config(_job(model_id="turboderp/Qwen3-8B-exl3", revision="main"))
    with pytest.raises(ModelError, match="almost-empty"):
        resolve_config(_job(model_id="turboderp/Qwen3.8-27B-exl3", revision=""))
    with pytest.raises(ModelError, match="almost-empty|revision is required"):
        resolve_config(_job(model_id="turboderp/Qwen3.8-27B-exl3"))


def test_resolves_branch_alias_to_sha():
    cfg = resolve_config(_job(revision="4.0bpw"))
    assert cfg.revision == DEFAULT_MODEL_REVISION
    cfg = resolve_config(_job(
        model_id="turboderp/Qwen3.8-27B-exl3",
        revision="4.00bpw",
    ))
    assert cfg.revision == "113cf7ab958054860e43fb7f3063b1af19171095"


def test_llama31_and_flash_next_warnings():
    cfg = resolve_config(_job(
        model_id="turboderp/Llama-3.1-70B-Instruct-exl3",
        revision="4.0bpw",
    ))
    assert any("Llama 3.1" in w for w in cfg.warnings)
    cfg = resolve_config(_job(
        model_id="turboderp/Qwen3.8-Flash-Next-exl3",
        revision="2.05bpw",
    ))
    assert any("not recommended" in w for w in cfg.warnings)


def test_cache_size_rounded_and_covers_seq():
    cfg = resolve_config(_job(cache_size=4000, max_seq_len=4096))
    assert cfg.cache_size % 256 == 0
    assert cfg.cache_size >= 4096
    cfg = resolve_config(_job(max_seq_len=8192, cache_size=4096))
    assert cfg.cache_size >= 8192
    assert any("cache_size raised" in w for w in cfg.warnings)


def test_render_config_always_sets_limits_and_locks_down():
    yaml = render_tabby_config(
        model_dir="/runpod-volume/tabbyapi/models",
        model_name="turboderp__Qwen3-8B-exl3--1fd66d10f8fb",
        max_seq_len=4096,
        cache_size=4096,
        cache_mode="Q8",
        host="127.0.0.1",
        port=5000,
    )
    assert "max_seq_len: 4096" in yaml
    assert "cache_size: 4096" in yaml
    assert "host: 127.0.0.1" in yaml
    assert "web_ui: false" in yaml
    assert "log_auth_keys: false" in yaml
    assert "disable_auth: true" in yaml
    assert "0.0.0.0" not in yaml
    assert "send_tracebacks: false" in yaml
    with pytest.raises(Exception, match="non-loopback"):
        render_tabby_config(
            model_dir="/tmp",
            model_name="x",
            max_seq_len=4096,
            cache_size=4096,
            host="0.0.0.0",
        )


def test_4_0bpw_alias_on_default_model():
    cfg = resolve_config(_job(model_id="turboderp/Qwen3-8B-exl3", revision="4.0bpw"))
    assert cfg.revision == "1fd66d10f8fbdf071a0ff35842a2d1bf0df94b45"
