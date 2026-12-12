"""Static checks of Dockerfile, Hub metadata, and docs against the spec."""

import json
import os

from src.config import PARAMS
from src.paths import (
    DEFAULT_CACHE_SIZE,
    DEFAULT_MAX_SEQ_LEN,
    DEFAULT_MODEL_ID,
    DEFAULT_MODEL_REVISION,
    TABBYAPI_SHA,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXTRA_ENV = {"HF_TOKEN"}


def load(name):
    with open(os.path.join(ROOT, ".runpod", name)) as fh:
        return json.load(fh)


def test_required_files():
    for f in (
        "handler.py", "Dockerfile", "README.md", "LICENSE", "NOTICE",
        ".runpod/hub.json", ".runpod/tests.json", ".runpod/icon.png",
        "examples/smoke_test_request.json", "examples/dry_run.json",
        "test_input.json",
        "llms.txt", "AGENTS.md", "CITATION.cff", "openapi.yaml",
        "context7.json", "index.html", ".nojekyll", ".runpod/Dockerfile",
    ):
        assert os.path.exists(os.path.join(ROOT, f)), f


def test_hub_json():
    hub = load("hub.json")
    for k in ("title", "description", "type", "category", "config", "iconUrl"):
        assert hub.get(k), k
    assert hub["type"] == "serverless" and hub["category"] == "language"
    desc = hub["description"]
    assert "TabbyAPI" in desc and "EXL3" in desc
    assert "vLLM" in desc or "Gradio" in desc
    cfg = hub["config"]
    assert cfg["runsOn"] == "GPU" and cfg["containerDiskInGb"] == 80 and cfg["gpuCount"] == 1
    assert "ADA_24" in cfg["gpuIds"] and "Blackwell" in cfg["gpuIds"] and cfg["gpuIds"].startswith("ADA_24")
    assert "1g.24gb" in cfg["gpuIds"] and "2g.48gb" in cfg["gpuIds"]
    assert "12.8" in cfg["allowedCudaVersions"]
    known = {p.env for p in PARAMS if p.env} | EXTRA_ENV
    keys = [e["key"] for e in cfg["env"]]
    assert len(keys) == len(set(keys))
    required = {
        "MODEL_ID", "MODEL_REVISION", "MAX_SEQ_LEN", "CACHE_SIZE",
        "TABBYAPI_HOST", "HF_TOKEN",
    }
    assert required <= set(keys)
    assert set(keys) <= known, set(keys) - known
    for preset in cfg["presets"]:
        assert set(preset["defaults"]) <= set(keys), preset["name"]
        # Every preset must pin context limits.
        assert int(preset["defaults"].get("MAX_SEQ_LEN") or 0) >= 256
        assert int(preset["defaults"].get("CACHE_SIZE") or 0) >= 256
        assert preset["defaults"].get("TABBYAPI_HOST", "127.0.0.1") == "127.0.0.1"
    names = [p["name"] for p in cfg["presets"]]
    assert any("8B" in n and "4.0" in n for n in names)
    assert any("Quick test" in n for n in names)
    assert any("27B" in n for n in names)
    for e in cfg["env"]:
        inp = e["input"]
        assert inp["type"] in {"string", "number", "boolean", "huggingface"}
        if inp["type"] == "number" and "min" in inp:
            assert inp["min"] <= inp["default"] <= inp["max"]
        if e["key"] == "TABBYAPI_HOST":
            assert inp["default"] == "127.0.0.1"
        if e["key"] == "MODEL_ID":
            assert inp["default"] == DEFAULT_MODEL_ID
        if e["key"] == "MODEL_REVISION":
            assert inp["default"] == DEFAULT_MODEL_REVISION
        if e["key"] in {"MAX_SEQ_LEN", "CACHE_SIZE"}:
            assert inp["default"] == 4096
        if e["key"] == "HF_TOKEN":
            assert "secret" in inp["description"].lower() or "RUNPOD_SECRET" in inp["description"]
        for o in inp.get("options", []):
            assert o["label"] and o["value"] is not None


def test_tests_json():
    t = load("tests.json")
    assert t["config"]["gpuTypeId"] == "NVIDIA GeForce RTX 4090"
    assert t["config"]["gpuCount"] == 1
    assert len(t["tests"]) == 1
    case = t["tests"][0]
    assert case["name"] == "tabbyapi_qwen3_8b_exl3_smoke"
    assert case["input"]["model_id"] == DEFAULT_MODEL_ID
    assert case["input"]["revision"] == DEFAULT_MODEL_REVISION
    assert case["input"]["messages"][0]["content"] == "Reply with the single word pong."
    assert case["input"]["max_tokens"] == 16
    assert case["input"]["temperature"] == 0
    assert case["input"]["max_seq_len"] == DEFAULT_MAX_SEQ_LEN
    assert case["input"]["cache_size"] == DEFAULT_CACHE_SIZE
    assert case.get("timeout", 0) >= 900_000


def test_dockerfile_pins_and_does_not_bake_weights():
    text = open(os.path.join(ROOT, "Dockerfile")).read()
    lowered = text.lower()
    assert f"TABBYAPI_SHA={TABBYAPI_SHA}" in text
    assert "pip install .[cu12]" in text
    assert "2.9.0" in text
    assert "1.6.7" in text
    assert "python 3.12" in lowered or "python3.12" in lowered or "sys.version_info[:2] == (3, 12)" in text
    assert "snapshot_download" not in text
    assert "huggingface-cli download" not in text
    assert "hf download" not in lowered
    install_lines = "\n".join(
        ln for ln in text.splitlines()
        if ln.lstrip().startswith("RUN") or "pip install" in ln or "apt-get install" in ln
    ).lower()
    assert "vllm" not in install_lines
    assert "gradio" not in install_lines
    assert "exllamav2" not in install_lines
    assert "tensorrt" not in install_lines
    assert "infinity-emb" not in install_lines
    assert "infinity-emb" in text  # mentioned only as something we do NOT install
    assert ".[extras]" in text or "infinity-emb" in text
    assert "pip install .[extras]" not in text
    assert "ghcr.io/theroyallab/tabbyapi:latest" in text  # mentioned as something not to use
    assert "FROM ghcr.io/theroyallab/tabbyapi" not in text
    assert "EXPOSE 5000" not in text
    assert 'CMD ["python", "-u", "/app/handler.py"]' in text
    assert "Qwen3-8B-exl3" in text
    assert DEFAULT_MODEL_REVISION in text


def test_readme_and_notice_and_license():
    readme = open(os.path.join(ROOT, "README.md"), encoding="utf-8").read()
    notice = open(os.path.join(ROOT, "NOTICE"), encoding="utf-8").read()
    license_text = open(os.path.join(ROOT, "LICENSE"), encoding="utf-8").read()
    assert "GNU AFFERO GENERAL PUBLIC LICENSE" in license_text
    assert "MIT License" not in license_text
    for text in (readme, notice):
        assert "AGPL-3.0" in text or "Affero" in text
        assert "Apache-2.0" in text or "Apache License" in text
        assert "kingbri" in text and "Splice86" in text and "Turboderp" in text
        assert "Qwen" in text or "Alibaba" in text
    assert "MIT" not in readme.split("## License")[0] or "not MIT" in notice.lower() or "not describe" in notice.lower()
    assert "Do not describe this" in notice or "cannot be called MIT" in notice.lower() or "not MIT" in notice.lower()
    assert DEFAULT_MODEL_ID in readme
    assert TABBYAPI_SHA in readme
    assert DEFAULT_MODEL_REVISION in readme
    assert "4.0bpw" in readme
    assert "4.849" in readme or "4.85" in readme
    assert "vLLM" in readme and "GGUF" in readme
    assert "not baked" in readme.lower() or "are **not** baked" in readme.lower() or "**Not** baked" in readme
    assert "web UI" in readme or "web ui" in readme.lower()
    assert "127.0.0.1" in readme
    assert "Llama 3.1" in readme
    assert "production" in readme.lower()
    assert "max_seq_len" in readme and "cache_size" in readme
    assert "main" in readme and "empty" in readme.lower()
    # Do not advertise EXL2 as supported.
    assert "EXL2 is not supported" in readme or "EXL2 is not" in readme


def test_handler_refresh_worker_false_and_no_web_ui():
    text = open(os.path.join(ROOT, "handler.py"), encoding="utf-8").read()
    assert "refresh_worker\"] = False" in text or "refresh_worker'] = False" in text
    assert "gradio" not in text.lower()
