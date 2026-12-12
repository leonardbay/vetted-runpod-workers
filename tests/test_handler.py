"""Handler tests with a mocked vLLM engine. No GPU, no weights."""

from __future__ import annotations

from pathlib import Path

from PIL import Image

import handler
from src.inference import openai_completion, reset_engine, set_engine, Sampling
from src.media import to_data_url
from src.paths import DEFAULT_MODEL_ID


class FakeEngine:
    model_id = DEFAULT_MODEL_ID

    def __init__(self, text: str = "HELLO WORLD"):
        self.text = text
        self.calls: list[tuple] = []

    def chat(self, messages, sampling: Sampling):
        self.calls.append((messages, sampling))
        return openai_completion(model=self.model_id, text=self.text, usage={
            "prompt_tokens": 10,
            "completion_tokens": 3,
            "total_tokens": 13,
        })


def _png(path: Path, size=(32, 24), color=(255, 255, 255)):
    Image.new("RGB", size, color).save(path)
    return path


def setup_function():
    reset_engine()


def teardown_function():
    reset_engine()


def test_handler_helper_ocr_with_data_url(tmp_path):
    img = _png(tmp_path / "sign.png")
    engine = FakeEngine("The sign says HELLO WORLD.")
    set_engine(engine, key=None)
    # Bypass GPU / weight download: patch gpu_info, ensure_models, get_engine
    import src.inference as inf
    import src.models as models

    orig_gpu = inf.gpu_info
    orig_ensure = models.ensure_models
    orig_get = inf.get_engine
    inf.gpu_info = lambda: {"gpu": True, "name": "Fake", "memory_gb": 24}
    models.ensure_models = lambda cfg, token, progress=None: "/tmp/fake-model"
    inf.get_engine = lambda cfg, model_path, progress=None: engine
    # handler imports these inside _handle; patch the modules they import from.
    try:
        result = handler.handler({
            "id": "local-test",
            "input": {
                "image_url": to_data_url(str(img)),
                "task": "ocr",
                "greedy": True,
                "max_tokens": 64,
            },
        })
    finally:
        inf.gpu_info = orig_gpu
        models.ensure_models = orig_ensure
        inf.get_engine = orig_get

    assert result["refresh_worker"] is False
    assert result["status"] == "completed"
    assert result["choices"][0]["message"]["content"]
    assert "HELLO WORLD" in result["choices"][0]["message"]["content"]
    assert result["model"] == DEFAULT_MODEL_ID
    assert result["usage"]["total_tokens"] == 13
    assert engine.calls, "engine.chat should have been called"
    sampling = engine.calls[0][1]
    assert sampling.greedy is True
    assert sampling.temperature == 0.0


def test_handler_openai_messages_multi_image(tmp_path):
    a = to_data_url(str(_png(tmp_path / "a.png", color=(255, 0, 0))))
    b = to_data_url(str(_png(tmp_path / "b.png", color=(0, 255, 0))))
    engine = FakeEngine("Two pages compared.")
    import src.inference as inf
    import src.models as models
    orig_gpu, orig_ensure, orig_get = inf.gpu_info, models.ensure_models, inf.get_engine
    inf.gpu_info = lambda: {"gpu": True, "name": "Fake"}
    models.ensure_models = lambda cfg, token, progress=None: "/tmp/fake-model"
    inf.get_engine = lambda cfg, model_path, progress=None: engine
    try:
        result = handler.handler({
            "input": {
                "messages": [{
                    "role": "user",
                    "content": [
                        {"type": "image_url", "image_url": {"url": a}},
                        {"type": "image_url", "image_url": {"url": b}},
                        {"type": "text", "text": "Compare these."},
                    ],
                }],
                "max_tokens": 32,
            }
        })
    finally:
        inf.gpu_info, models.ensure_models, inf.get_engine = orig_gpu, orig_ensure, orig_get
    assert result["status"] == "completed"
    assert "compared" in result["choices"][0]["message"]["content"].lower()
    messages = engine.calls[0][0]
    image_parts = [p for p in messages[0]["content"] if p.get("type") == "image_url"]
    assert len(image_parts) == 2


def test_handler_batch_returns_manifest_not_sidecars(tmp_path, monkeypatch):
    import zipfile
    import src.inference as inf
    import src.models as models
    from src import media as media_mod

    examples = tmp_path / "examples" / "datasets"
    examples.mkdir(parents=True)
    zpath = examples / "tiny_docs.zip"
    with zipfile.ZipFile(zpath, "w") as z:
        p = tmp_path / "p1.png"
        _png(p)
        z.write(p, "p1.png")
        p2 = tmp_path / "p2.png"
        _png(p2, color=(0, 0, 255))
        z.write(p2, "p2.png")

    monkeypatch.setattr(media_mod, "packaged_examples_dir", lambda: str(tmp_path / "examples"))
    engine = FakeEngine("SHIPPING MANIFEST")
    orig_gpu, orig_ensure, orig_get = inf.gpu_info, models.ensure_models, inf.get_engine
    inf.gpu_info = lambda: {"gpu": True, "name": "Fake"}
    models.ensure_models = lambda cfg, token, progress=None: "/tmp/fake-model"
    inf.get_engine = lambda cfg, model_path, progress=None: engine
    monkeypatch.setenv("OUTPUT_ROOT", str(tmp_path / "runs"))
    try:
        result = handler.handler({
            "id": "batch-1",
            "input": {
                "dataset_url": "examples/datasets/tiny_docs.zip",
                "task": "ocr",
                "greedy": True,
                "max_tokens": 64,
                "run_name": "unit-batch",
            },
        })
    finally:
        inf.gpu_info, models.ensure_models, inf.get_engine = orig_gpu, orig_ensure, orig_get

    assert result["refresh_worker"] is False
    assert result["status"] == "completed"
    assert "results" in result
    assert len(result["results"]) == 2
    for row in result["results"]:
        assert row["text"]
        assert "file" in row
        assert "caption" not in row
    # No sidecar .txt contract
    assert "captions" not in result
    run_dir = tmp_path / "runs" / "unit-batch"
    assert (run_dir / "results.json").is_file()
    txts = list(run_dir.rglob("*.txt"))
    # README.md may exist; .txt sidecars must not
    assert txts == []


def test_handler_rejects_secrets():
    result = handler.handler({"input": {"image_url": "https://example.com/a.png", "hf_token": "hf_leak"}})
    assert "error" in result
    assert "hf_leak" not in str(result)
    assert result["refresh_worker"] is False


def test_handler_dry_run_no_gpu(monkeypatch, tmp_path):
    img = _png(tmp_path / "a.png")
    import src.models as models
    models_check = models.check_access
    models.check_access = lambda cfg, token: {"ok": True, "model_id": cfg.model_id, "revision": cfg.model_revision, "gated": False}
    try:
        result = handler.handler({
            "input": {
                "dry_run": True,
                "image_url": to_data_url(str(img)),
                "task": "ocr",
            }
        })
    finally:
        models.check_access = models_check
    assert result["dry_run"] is True
    assert result["status"] == "ok"
    assert result["images"] == 1
    assert result["refresh_worker"] is False
    assert "choices" not in result


def test_handler_refresh_worker_false_on_error():
    result = handler.handler({"input": {}})
    assert "error" in result
    assert result["refresh_worker"] is False


def test_empty_model_output_is_error(tmp_path):
    img = _png(tmp_path / "a.png")
    engine = FakeEngine("   ")
    import src.inference as inf
    import src.models as models
    orig_gpu, orig_ensure, orig_get = inf.gpu_info, models.ensure_models, inf.get_engine
    inf.gpu_info = lambda: {"gpu": True, "name": "Fake"}
    models.ensure_models = lambda *a, **k: "/tmp/fake-model"
    inf.get_engine = lambda *a, **k: engine
    try:
        result = handler.handler({
            "input": {"image_url": to_data_url(str(img)), "task": "ocr", "greedy": True}
        })
    finally:
        inf.gpu_info, models.ensure_models, inf.get_engine = orig_gpu, orig_ensure, orig_get
    assert result["status"] == "error"
    assert result["refresh_worker"] is False
