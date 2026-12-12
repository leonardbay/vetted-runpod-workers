import json
import os
from pathlib import Path

import yaml

from src.config import resolve_config
from src.secret_utils import redact
from src.train import (
    TrainingError, assert_sv_features, official_batch_size, s1_config_rel,
    s1_train_command, s2_config_rel, s2_train_command, write_s1_config,
    write_s2_config,
)


def _cfg(**kw):
    base = {"dataset_url": "https://example.com/d.zip", "speaker_name": "zxowl"}
    base.update(kw)
    return resolve_config(base, env={})


def test_s2_script_and_config_branching():
    assert s2_config_rel("v2ProPlus") == "GPT_SoVITS/configs/s2v2ProPlus.json"
    assert s2_config_rel("v2Pro") == "GPT_SoVITS/configs/s2v2Pro.json"
    assert s2_config_rel("v5turbo") == "GPT_SoVITS/configs/s2.json"
    assert s2_config_rel("v4") == "GPT_SoVITS/configs/s2.json"
    cmd = s2_train_command("/tmp/tmp_s2.json", "v2ProPlus")
    assert cmd[-2:] == ["--config", "/tmp/tmp_s2.json"]
    assert cmd[-3].endswith("s2_train.py")
    lora = s2_train_command("/tmp/tmp_s2.json", "v5turbo")
    assert lora[-3].endswith("s2_train_v3_lora.py")
    assert s1_train_command("/tmp/tmp_s1.yaml")[-2:] == ["--config_file", "/tmp/tmp_s1.yaml"]
    assert s1_config_rel("v2ProPlus") == "GPT_SoVITS/configs/s1longer-v2.yaml"


def test_write_s2_and_s1_configs(tmp_path):
    gsv = os.environ.get("GPT_SOVITS_DIR")
    if not gsv or not os.path.isdir(os.path.join(gsv, "GPT_SoVITS", "configs")):
        import pytest
        pytest.skip("pinned GPT-SoVITS checkout not available")
    cfg = _cfg(version="v2ProPlus", sovits_epochs=1, gpt_epochs=1)
    exp = str(tmp_path / "logs" / "exp1")
    os.makedirs(exp, exist_ok=True)
    s2 = write_s2_config(
        cfg, exp_name="exp1", exp_dir=exp, tmp_path=str(tmp_path / "tmp_s2.json"),
        batch_size=2, pretrained_s2g="/cache/v2Pro/s2Gv2ProPlus.pth",
        pretrained_s2d="/cache/v2Pro/s2Dv2ProPlus.pth", is_half=True,
    )
    data = json.loads(Path(s2).read_text())
    assert data["train"]["epochs"] == 1
    assert data["train"]["fp16_run"] is True
    assert data["train"]["if_save_every_weights"] is True
    assert data["train"]["save_every_epoch"] == 1
    assert data["model"]["version"] == "v2ProPlus"
    assert data["name"] == "exp1"

    s1 = write_s1_config(
        cfg, exp_name="exp1", exp_dir=exp, tmp_path=str(tmp_path / "tmp_s1.yaml"),
        batch_size=2, pretrained_s1="/cache/s1v3.ckpt", is_half=True,
    )
    y = yaml.safe_load(Path(s1).read_text())
    assert y["train"]["epochs"] == 1
    assert y["train"]["precision"] == "16-mixed"
    assert y["train"]["if_save_every_weights"] is True
    assert y["train_semantic_path"].endswith("6-name2semantic.tsv")
    assert y["train_phoneme_path"].endswith("2-name2text.txt")


def test_fp16_run_follows_is_half(tmp_path):
    gsv = os.environ.get("GPT_SOVITS_DIR")
    if not gsv or not os.path.isdir(os.path.join(gsv, "GPT_SoVITS", "configs")):
        import pytest
        pytest.skip("pinned GPT-SoVITS checkout not available")
    cfg = _cfg()
    exp = str(tmp_path / "logs" / "exp1")
    os.makedirs(exp, exist_ok=True)
    s2 = write_s2_config(
        cfg, exp_name="exp1", exp_dir=exp, tmp_path=str(tmp_path / "tmp_s2.json"),
        batch_size=4, pretrained_s2g="/g.pth", pretrained_s2d="/d.pth", is_half=False,
    )
    data = json.loads(Path(s2).read_text())
    assert data["train"]["fp16_run"] is False
    assert data["train"]["batch_size"] == 2  # halved when not is_half, like webui.py


def test_batch_size_capped_by_clips():
    # 24 GB v2ProPlus official default is 12, but a 4-clip smoke set must not exceed 4.
    assert official_batch_size("v2ProPlus", 24.0, 4, 0) == 4
    assert official_batch_size("v5turbo", 24.0, 8, 0) == 3  # 24//8
    assert official_batch_size("v2ProPlus", 24.0, 4, 1) == 1


def test_redact_secrets(monkeypatch):
    monkeypatch.setenv("HF_TOKEN", "hf_supersecret_token_value")
    from src.secret_utils import RedactFilter
    # Rebuild the filter against the new env.
    text = "authorization: hf_supersecret_token_value trailed"
    assert "hf_supersecret_token_value" not in redact(text)
    assert "***" in redact(text)


def test_official_pythonpath_includes_text_package():
    from src.train import official_pythonpath
    path = official_pythonpath("")
    assert "/GPT_SoVITS" in path
    assert path.split(":")  # non-empty
    # A second call must not duplicate when already present.
    path2 = official_pythonpath(path)
    assert path2.count("GPT_SoVITS") == path.count("GPT_SoVITS")


def test_assert_sv_features_uses_official_7_sv_cn(tmp_path):
    exp = tmp_path / "exp"
    exp.mkdir()
    # Wrong name from an earlier draft of the spec must not count.
    fake = exp / "5.1-sv"
    fake.mkdir()
    (fake / "clip.pt").write_bytes(b"nope")
    try:
        assert_sv_features(str(exp))
        raise AssertionError("expected TrainingError")
    except TrainingError as exc:
        assert "7-sv_cn" in str(exc)
    official = exp / "7-sv_cn"
    official.mkdir()
    (official / "0001.wav.pt").write_bytes(b"ok")
    assert assert_sv_features(str(exp)).endswith("7-sv_cn")
