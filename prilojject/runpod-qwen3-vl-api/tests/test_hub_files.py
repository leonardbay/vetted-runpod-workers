"""Static checks of .runpod/hub.json, tests.json, Dockerfile, and docs against the spec."""
import json
import os

from src.config import PARAMS
from src.paths import (
    DEFAULT_MAX_MODEL_LEN,
    DEFAULT_MAX_PIXELS,
    DEFAULT_MIN_PIXELS,
    DEFAULT_MODEL_ID,
    DEFAULT_MODEL_REVISION,
    QWEN3_VL_SHA,
    VLLM_VERSION,
)
from src.presets import OCR_PROMPT

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXTRA_ENV = {"HF_TOKEN"}


def load(name):
    with open(os.path.join(ROOT, ".runpod", name)) as fh:
        return json.load(fh)


def test_required_files():
    for f in (
        "handler.py", "Dockerfile", "README.md", "LICENSE", "LICENSE.upstream",
        "NOTICE",
        ".runpod/hub.json", ".runpod/tests.json", ".runpod/icon.png",
        "examples/datasets/tiny_docs.zip", "examples/SOURCES.md",
        "llms.txt", "AGENTS.md", "CITATION.cff", "openapi.yaml", "context7.json",
        "scripts/smoke_test.py", "index.html", ".runpod/Dockerfile",
    ):
        assert os.path.exists(os.path.join(ROOT, f)), f


def test_hub_json():
    hub = load("hub.json")
    for k in ("title", "description", "type", "category", "config", "iconUrl"):
        assert hub.get(k), k
    assert hub["type"] == "serverless" and hub["category"] == "image"
    desc = hub["description"].lower()
    assert "vllm" in desc
    assert "openai" in desc or "chat.completions" in desc
    assert "captioner" in desc or "qwen-vl-caption" in desc or "lora" in desc
    assert "gradio" in desc
    cfg = hub["config"]
    assert cfg["runsOn"] == "GPU" and cfg["containerDiskInGb"] == 80 and cfg["gpuCount"] == 1
    assert "ADA_24" in cfg["gpuIds"] and "Blackwell" in cfg["gpuIds"] and cfg["gpuIds"].startswith("ADA_24")
    assert "1g.24gb" in cfg["gpuIds"] and "2g.48gb" in cfg["gpuIds"]
    assert "13.0" in cfg["allowedCudaVersions"]
    known = {p.env for p in PARAMS if p.env} | EXTRA_ENV
    keys = [e["key"] for e in cfg["env"]]
    assert len(keys) == len(set(keys))
    required = {
        "MODEL_ID", "MODEL_REVISION", "TASK", "MAX_MODEL_LEN",
        "MAX_PIXELS", "MIN_PIXELS", "DATASET_URL", "IMAGE_URL",
        "HF_OUTPUT_REPO", "HF_TOKEN",
    }
    assert required <= set(keys)
    assert set(keys) <= known, set(keys) - known
    for preset in cfg["presets"]:
        assert set(preset["defaults"]) <= set(keys), preset["name"]
    names = [p["name"] for p in cfg["presets"]]
    assert any("OCR" in n or "ocr" in n.lower() for n in names)
    assert any("Quick test" in n for n in names)
    assert any("VQA" in n or "screenshot" in n.lower() for n in names)
    for e in cfg["env"]:
        inp = e["input"]
        assert inp["type"] in {"string", "number", "boolean", "huggingface"}
        if inp["type"] == "number" and "min" in inp:
            assert inp["min"] <= inp["default"] <= inp["max"]
        if inp["type"] == "boolean":
            assert {inp["trueValue"], inp["falseValue"]} == {"true", "false"}
        for o in inp.get("options", []):
            assert o["label"] and o["value"] is not None
        if e["key"] == "MAX_MODEL_LEN":
            assert inp["default"] == DEFAULT_MAX_MODEL_LEN
        if e["key"] == "MAX_PIXELS":
            assert inp["default"] == DEFAULT_MAX_PIXELS
        if e["key"] == "MIN_PIXELS":
            assert inp["default"] == DEFAULT_MIN_PIXELS


def test_tests_json():
    t = load("tests.json")
    assert t["config"]["gpuTypeId"] == "NVIDIA GeForce RTX 4090"
    assert t["config"]["gpuCount"] == 1
    assert len(t["tests"]) == 1
    case = t["tests"][0]
    assert case["name"] == "qwen3_vl_4b_ocr_smoke"
    assert case["input"]["model_id"] == DEFAULT_MODEL_ID
    assert case["input"]["task"] == "ocr"
    assert case["input"]["greedy"] is True
    assert case["input"]["max_tokens"] == 256
    assert "tiny_docs.zip" in case["input"]["dataset_url"]
    assert "prilojject/runpod-qwen3-vl-api/main" in case["input"]["dataset_url"]
    assert case.get("timeout", 0) >= 1_200_000
    assert "13.0" in t["config"]["allowedCudaVersions"]
    assert all(v.startswith("13.") for v in t["config"]["allowedCudaVersions"])


def test_dockerfile_pins_and_does_not_bake_weights():
    text = open(os.path.join(ROOT, "Dockerfile"), encoding="utf-8").read()
    lowered = text.lower()
    assert f"QWEN3_VL_SHA={QWEN3_VL_SHA}" in text
    assert f"VLLM_VERSION={VLLM_VERSION}" in text or f"vllm=={VLLM_VERSION}" in text
    assert "qwen-vl-utils==0.0.14" in open(os.path.join(ROOT, "requirements.txt")).read()
    assert "snapshot_download" not in text
    assert "huggingface-cli download" not in text
    assert "hf download" not in lowered
    assert "install gradio" not in lowered and "gradio==" not in lowered
    assert "pip install dashscope" not in lowered and "dashscope==" not in lowered
    assert "web_demo_mm" not in lowered
    assert "Qwen2.5-VL" not in text
    assert "florence" not in lowered
    assert 'CMD ["python", "-u", "/app/handler.py"]' in text
    # Weights must not be copied in.
    assert "COPY weights" not in text and "COPY models" not in text


def test_readme_and_notice_cover_apache_and_positioning():
    readme = open(os.path.join(ROOT, "README.md"), encoding="utf-8").read()
    notice = open(os.path.join(ROOT, "NOTICE"), encoding="utf-8").read()
    for text in (readme, notice):
        assert "Apache-2.0" in text or "Apache License" in text
        assert "Alibaba" in text or "Qwen" in text
    assert "Qwen Research License" in readme or "Qwen2.5-VL-3B" in readme
    assert "runpod-qwen-vl-caption" in readme
    assert "vLLM" in readme
    assert "chat.completions" in readme or "OpenAI" in readme
    assert DEFAULT_MODEL_ID in readme
    assert QWEN3_VL_SHA in readme
    assert DEFAULT_MODEL_REVISION in readme
    assert OCR_PROMPT in readme
    assert "1280*32*32" in readme or str(DEFAULT_MAX_PIXELS) in readme
    assert "bfloat16" in readme
    assert "not" in readme.lower() and "baked" in readme.lower()
    assert "sidecar" in readme.lower()
    assert "targetCommitish=main" in readme or "targetCommitish" in readme


def test_handler_refresh_worker_false():
    text = open(os.path.join(ROOT, "handler.py"), encoding="utf-8").read()
    assert 'refresh_worker"] = False' in text or "refresh_worker'] = False" in text
    assert "import gradio" not in text.lower() and "from gradio" not in text.lower()
    assert "import dashscope" not in text.lower() and "from dashscope" not in text.lower()


def test_no_caption_sidecar_contract_in_source():
    for rel in ("handler.py", "src/outputs.py", "src/media.py"):
        text = open(os.path.join(ROOT, rel), encoding="utf-8").read()
        assert "sidecar .txt" not in text.lower() or "not" in text.lower()
        # Must not write kohya-style adjacent captions as the primary output.
        assert "write_captions_json" not in text
        assert "select_images_for_caption" not in text


def test_icon_is_png():
    path = os.path.join(ROOT, ".runpod", "icon.png")
    data = open(path, "rb").read(8)
    assert data.startswith(b"\x89PNG")


def test_runpod_dockerfile_pins_tested_digest():
    text = open(os.path.join(ROOT, ".runpod", "Dockerfile"), encoding="utf-8").read()
    assert "sha256:cd7f6cf3c7bed248d364f61bb20f87422e563611d3d5ae8da1a43ad90a439752" in text
    assert "targetCommitish" in text
    assert "FROM ghcr.io/prilojject/runpod-qwen3-vl-api" in text
    # Must be a digest pin, not a floating tag alone.
    assert "@sha256:" in text
