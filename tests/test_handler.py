import io
import os
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

import handler as handler_mod
from src.config import resolve_config


def test_handler_rejects_secrets_without_calling_generate(monkeypatch):
    called = {"gen": False}

    def boom(*_a, **_k):
        called["gen"] = True
        raise AssertionError("generate must not run")

    monkeypatch.setattr(handler_mod, "has_volume", lambda: False)
    out = handler_mod.handler({"id": "local-test", "input": {
        "image_url": "https://example.com/a.jpg",
        "hf_token": "hf_should_never_be_accepted",
    }})
    assert "error" in out
    assert "secret" in out["error"].lower() or "invalid input" in out["error"]
    assert out.get("refresh_worker") is False
    assert called["gen"] is False


def test_handler_dry_run_with_mocks(tmp_path, monkeypatch):
    img = tmp_path / "in.jpg"
    Image.new("RGB", (64, 48), (20, 40, 80)).save(img)

    def fake_prepare(cfg, work_dir):
        arr = np.array(Image.open(img).convert("RGB"))
        from src.image_input import ImageReport
        return arr, ImageReport(source="mock", path=str(img), width=64, height=48)

    def fake_access(cfg, token):
        assert token is None or token
        return {"ok": True, "repos": [{"name": "transformer", "gated": False}]}

    monkeypatch.setattr("src.image_input.prepare_image", fake_prepare)
    # handler imports prepare_image inside _handle, so patch the module used at call time
    import src.image_input as image_input
    monkeypatch.setattr(image_input, "prepare_image", fake_prepare)
    import src.models as models
    monkeypatch.setattr(models, "check_access", fake_access)

    out = handler_mod.handler({"id": "local-dry", "input": {
        "dry_run": True,
        "image_url": "https://example.com/a.jpg",
        "variant": "f1",
        "prompt": "The camera slowly moves forward, light clouds drift across the sky.",
        "run_name": "unit-dry",
    }})
    assert out["refresh_worker"] is False
    assert out["dry_run"] is True
    assert out["status"] == "ok"
    assert out["config"]["variant"] == "f1"
    assert out["config"]["steps"] == 25
    assert "hf_token" not in out["config"]


def test_handler_generate_mocked(tmp_path, monkeypatch):
    img = tmp_path / "in.jpg"
    Image.new("RGB", (64, 48), (20, 40, 80)).save(img)
    mp4 = tmp_path / "out.mp4"
    mp4.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64)

    def fake_prepare(cfg, work_dir):
        arr = np.zeros((48, 64, 3), dtype=np.uint8)
        from src.image_input import ImageReport
        return arr, ImageReport(source="mock", path=str(img), width=64, height=48)

    class FakeModels:
        high_vram = False
        free_mem_gb = 22.0

    def fake_load(cfg, token, progress=None):
        return FakeModels()

    def fake_generate(cfg, image_np, output_path, models, progress=None):
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        with open(output_path, "wb") as f:
            f.write(mp4.read_bytes())
        return output_path

    def fake_gpu():
        return {"gpu": True, "name": "mock-gpu"}

    import src.image_input as image_input
    monkeypatch.setattr(image_input, "prepare_image", fake_prepare)
    import src.models as models
    monkeypatch.setattr(models, "load_models", fake_load)
    import src.generate as generate
    monkeypatch.setattr(generate, "generate_video", fake_generate)
    monkeypatch.setattr(generate, "gpu_info", fake_gpu)
    monkeypatch.setattr(handler_mod, "has_volume", lambda: True)
    monkeypatch.setattr(handler_mod, "output_root", lambda: str(tmp_path / "runs"))
    monkeypatch.setenv("OUTPUT_ROOT", str(tmp_path / "runs"))

    out = handler_mod.handler({"id": "local-gen", "input": {
        "image_url": "https://example.com/a.jpg",
        "variant": "f1",
        "total_second_length": 1,
        "steps": 25,
        "use_teacache": True,
        "seed": 31337,
        "run_name": "unit-gen",
        "return_video_in_response": False,
    }})
    assert out.get("error") is None, out
    assert out["status"] == "completed"
    assert out["refresh_worker"] is False
    assert out["gpu"]["gpu"] is True
    assert out["config"]["variant"] == "f1"
    assert "artifacts" in out
    assert out["artifacts"]["size_bytes"] > 0
    assert out["artifacts"]["mp4_file"].endswith(".mp4")
