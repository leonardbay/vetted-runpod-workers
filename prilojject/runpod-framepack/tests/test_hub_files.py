import json
import os

from src.config import PARAMS
from src.paths import (
    F1_TRANSFORMER_REVISION,
    FRAMEPACK_SHA,
    HUNYUAN_REVISION,
    SIGLIP_REVISION,
    USEFUL_WEIGHTS_GIB,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXTRA_ENV = {"HF_TOKEN", "JOB_TIMEOUT_SECONDS", "MODEL_REVISION"}


def load(name):
    with open(os.path.join(ROOT, ".runpod", name)) as fh:
        return json.load(fh)


def test_required_files():
    for f in (
        "handler.py", "Dockerfile", "README.md", "LICENSE", "LICENSE.upstream",
        "LICENSE.hunyuan", "NOTICE",
        ".runpod/hub.json", ".runpod/tests.json", ".runpod/icon.png",
        "examples/images/pd_smoke.jpg", "examples/SOURCES.md",
        "llms.txt", "AGENTS.md", "CITATION.cff", "openapi.yaml", "context7.json",
    ):
        assert os.path.exists(os.path.join(ROOT, f)), f


def test_hub_json():
    hub = load("hub.json")
    for k in ("title", "description", "type", "category", "config", "iconUrl"):
        assert hub.get(k), k
    assert hub["type"] == "serverless" and hub["category"] == "video"
    cfg = hub["config"]
    assert cfg["runsOn"] == "GPU" and cfg["containerDiskInGb"] == 80 and cfg["gpuCount"] == 1
    assert "ADA_24" in cfg["gpuIds"] and "Blackwell" in cfg["gpuIds"] and cfg["gpuIds"].startswith("ADA_24")
    assert "1g.24gb" in cfg["gpuIds"] and "2g.48gb" in cfg["gpuIds"]
    # v1.0.1: Hub image uses torch 2.7.1+cu128 (Blackwell) -> CUDA 12.8+ drivers only.
    assert "12.8" in cfg["allowedCudaVersions"] and "12.6" not in cfg["allowedCudaVersions"]
    assert load("tests.json")["config"]["allowedCudaVersions"] == cfg["allowedCudaVersions"]
    known = {p.env for p in PARAMS if p.env} | EXTRA_ENV
    keys = [e["key"] for e in cfg["env"]]
    assert len(keys) == len(set(keys))
    required = {
        "VARIANT", "MODEL_REVISION", "IMAGE_URL", "PROMPT",
        "TOTAL_SECOND_LENGTH", "STEPS", "USE_TEACACHE",
        "HF_OUTPUT_REPO", "HF_TOKEN", "JOB_TIMEOUT_SECONDS",
    }
    assert required <= set(keys)
    assert set(keys) <= known, set(keys) - known
    for preset in cfg["presets"]:
        assert set(preset["defaults"]) <= set(keys), preset["name"]
    names = [p["name"] for p in cfg["presets"]]
    assert any("F1" in n and "5" in n for n in names)
    assert any("Quick test" in n and "1" in n for n in names)
    assert any("original" in n.lower() or "inverted" in n.lower() for n in names)
    for e in cfg["env"]:
        inp = e["input"]
        assert inp["type"] in {"string", "number", "boolean", "huggingface"}
        if inp["type"] == "number" and "min" in inp:
            assert inp["min"] <= inp["default"] <= inp["max"]
        if inp["type"] == "boolean":
            assert {inp["trueValue"], inp["falseValue"]} == {"true", "false"}
        for o in inp.get("options", []):
            assert o["label"] and o["value"] is not None
    # Default form values must not require a token for the public stack.
    token = next(e for e in cfg["env"] if e["key"] == "HF_TOKEN")
    assert "not need" in token["input"]["description"].lower() or "not required" in token["input"]["description"].lower() or "do not need" in token["input"]["description"].lower()


def test_tests_json():
    t = load("tests.json")
    assert t["config"]["gpuTypeId"] == "NVIDIA GeForce RTX 4090"
    assert t["config"]["gpuCount"] == 1
    assert len(t["tests"]) == 1
    case = t["tests"][0]
    assert case["name"] == "framepack_f1_1s_smoke"
    assert case["input"]["variant"] == "f1"
    assert case["input"]["total_second_length"] == 1
    assert case["input"]["steps"] == 25
    assert case["input"]["use_teacache"] is True
    assert case["input"]["seed"] == 31337
    assert "pd_smoke.jpg" in case["input"]["image_url"]
    assert "prilojject/runpod-framepack/main" in case["input"]["image_url"]
    assert case.get("timeout", 0) >= 1_800_000


def test_dockerfile_pins_sha_not_floating_main_or_windows_tag():
    text = open(os.path.join(ROOT, "Dockerfile")).read()
    assert f"FRAMEPACK_SHA={FRAMEPACK_SHA}" in text
    assert "git checkout ${FRAMEPACK_SHA}" in text
    assert "git clone" in text and "origin/main" not in text
    assert "--branch main" not in text
    assert "windows" in text.lower()  # mentioned as a tag to avoid
    assert "git checkout windows" not in text
    assert "git checkout ${" in text
    assert "gradio" in text.lower()
    # Gradio must be excluded, not installed.
    assert "gradio==" not in text
    assert "NOT installed" in text or "not installed" in text.lower() or "never installed" in text.lower()
    assert "cu126" in text
    assert "torch==2.6.0" in text or "cu126" in text
    assert "diffusers==0.33.1" in text
    assert "transformers==4.46.2" in text
    assert "python" in text.lower() and "3.10" in text
    assert 'CMD ["python", "-u", "/app/handler.py"]' in text
    # Weights must not be baked.
    assert "snapshot_download" not in text
    assert "huggingface-cli download" not in text
    assert "39.9" in text or "39.9 GiB" in text or "weights" in text.lower()


def test_readme_and_notice_cover_hunyuan_license():
    readme = open(os.path.join(ROOT, "README.md"), encoding="utf-8").read()
    notice = open(os.path.join(ROOT, "NOTICE"), encoding="utf-8").read()
    hunyuan = open(os.path.join(ROOT, "LICENSE.hunyuan"), encoding="utf-8").read()
    for text in (readme, notice):
        assert "Tencent Hunyuan Community License" in text
        assert "Copyright © 2024 Tencent" in text or "Copyright © 2024 Tencent" in notice
        assert "European Union" in text or "EU" in text
        assert "United Kingdom" in text or "UK" in text
        assert "South Korea" in text or "SK" in text
        assert "100 million" in text or "100 млн" in text or "100 million MAU" in text or "100 million monthly" in text
        assert "Powered by Tencent Hunyuan" in text
        assert "Apache-2.0" in text or "Apache License" in text
        assert "39.9" in text
        assert FRAMEPACK_SHA in text
    assert "TENCENT HUNYUAN COMMUNITY LICENSE AGREEMENT" in hunyuan
    # Must not claim the weights are Apache / public domain.
    assert "weights are Apache" not in readme.lower()
    assert "public domain" not in readme.lower() or "not treat" in notice.lower() or "do not" in readme.lower()
    assert "TeaCache" in readme
    assert "not lossless" in readme.lower() or "is not lossless" in readme
    assert F1_TRANSFORMER_REVISION in readme
    assert HUNYUAN_REVISION in readme
    assert SIGLIP_REVISION in readme
    assert "text-to-video" in readme.lower() or "P1" in readme
    assert "Gradio" in readme
    assert str(USEFUL_WEIGHTS_GIB) in readme


def test_handler_refresh_worker_false():
    text = open(os.path.join(ROOT, "handler.py"), encoding="utf-8").read()
    assert "refresh_worker\"] = False" in text or "refresh_worker'] = False" in text
    assert "demo_gradio" in text  # documented as the official source
    # Must not launch Gradio.
    assert "block.launch" not in text
    assert "import gradio" not in text
