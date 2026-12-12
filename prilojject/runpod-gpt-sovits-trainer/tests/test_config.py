import pytest

from src.config import ConfigError, resolve_config


def test_v2proplus_defaults():
    cfg = resolve_config({"dataset_url": "https://example.com/d.zip", "speaker_name": "zxowl"}, env={})
    assert cfg.version == "v2ProPlus"
    assert cfg.language == "en"
    assert cfg.train_stages == "both"
    assert cfg.sovits_epochs == 8 and cfg.gpt_epochs == 15
    assert cfg.num_samples == 0
    assert cfg.needs_sv is True
    assert cfg.is_lora_sovits is False
    assert cfg.seed == 1234


def test_v5turbo_version_defaults_not_v2_preset_epochs():
    cfg = resolve_config({
        "dataset_url": "https://example.com/d.zip", "version": "v5turbo", "speaker_name": "zxowl",
    }, env={})
    assert cfg.version == "v5turbo"
    assert cfg.sovits_epochs == 2 and cfg.gpt_epochs == 15
    assert cfg.is_lora_sovits is True
    assert cfg.needs_sv is False


def test_quick_preset():
    cfg = resolve_config({
        "dataset_url": "https://example.com/d.zip", "preset": "quick", "speaker_name": "zxowl",
    }, env={})
    assert cfg.version == "v2ProPlus"
    assert cfg.sovits_epochs == 1 and cfg.gpt_epochs == 1


def test_rejects_tokens_in_input():
    with pytest.raises(ConfigError) as ei:
        resolve_config({"dataset_url": "https://x/y.zip", "hf_token": "should-not-be-here"}, env={})
    assert "do not send tokens" in str(ei.value)


def test_out_of_scope_version_is_explicit():
    with pytest.raises(ConfigError) as ei:
        resolve_config({"dataset_url": "https://x/y.zip", "version": "v5dev"}, env={})
    assert "not in this worker's v1" in str(ei.value)


def test_rejects_asr_true():
    with pytest.raises(ConfigError) as ei:
        resolve_config({"dataset_url": "https://x/y.zip", "asr": True}, env={})
    assert "asr=true is not enabled" in str(ei.value)


def test_sovits_epoch_cap_for_v5():
    with pytest.raises(ConfigError) as ei:
        resolve_config({
            "dataset_url": "https://x/y.zip", "version": "v5turbo", "sovits_epochs": 20,
        }, env={})
    assert "official cap" in str(ei.value)


def test_env_overrides_and_missing_dataset():
    cfg = resolve_config(
        {"speaker_name": "zxowl", "dataset_url": "https://example.com/d.zip"},
        env={"VERSION": "v2Pro", "SOVITS_EPOCHS": "3", "LANGUAGE": "ja"},
    )
    assert cfg.version == "v2Pro" and cfg.sovits_epochs == 3 and cfg.language == "ja"
    with pytest.raises(ConfigError) as ei:
        resolve_config({"foo": 1}, env={})
    msg = str(ei.value)
    assert "unknown input field" in msg and "dataset" in msg


def test_hf_repo_without_token_is_error_unless_dry_run():
    with pytest.raises(ConfigError) as ei:
        resolve_config({
            "dataset_url": "https://x/y.zip", "hf_repo_id": "user/repo",
        }, env={})
    assert "HF_TOKEN" in str(ei.value)
    cfg = resolve_config({
        "dataset_url": "https://x/y.zip", "hf_repo_id": "user/repo", "dry_run": True,
    }, env={})
    assert any("HF_TOKEN" in w for w in cfg.warnings)
    assert "<presigned url>" not in str(cfg.public_dict())
