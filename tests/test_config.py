import pytest

from src.config import ConfigError, resolve_config
from src.paths import (
    DEFAULT_MAX_MODEL_LEN,
    DEFAULT_MAX_PIXELS,
    DEFAULT_MIN_PIXELS,
    DEFAULT_MODEL_ID,
    DEFAULT_MODEL_REVISION,
)
from src.presets import OCR_PROMPT


def test_default_helper_ocr_needs_media():
    with pytest.raises(ConfigError, match="messages|image_url|dataset_url"):
        resolve_config({})


def test_ocr_preset_prompt():
    cfg = resolve_config({"image_url": "https://example.com/page.png"})
    assert cfg.task == "ocr"
    assert cfg.prompt_text == OCR_PROMPT
    assert cfg.model_id == DEFAULT_MODEL_ID
    assert cfg.model_revision == DEFAULT_MODEL_REVISION
    assert cfg.max_model_len == DEFAULT_MAX_MODEL_LEN
    assert cfg.max_pixels == DEFAULT_MAX_PIXELS
    assert cfg.min_pixels == DEFAULT_MIN_PIXELS
    assert cfg.greedy is False


def test_quick_preset_is_greedy():
    cfg = resolve_config({"image_url": "https://example.com/a.png", "preset": "quick"})
    assert cfg.greedy is True
    assert cfg.temperature == 0.0
    assert cfg.max_tokens == 256
    assert cfg.task == "ocr"


def test_custom_prompt_wins_over_preset():
    cfg = resolve_config({
        "image_url": "https://example.com/a.png",
        "task": "ocr",
        "prompt": "List every heading.",
    })
    assert cfg.prompt_text == "List every heading."


def test_vqa_requires_question():
    with pytest.raises(ConfigError, match="question"):
        resolve_config({"image_url": "https://example.com/a.png", "task": "vqa"})


def test_vqa_uses_question():
    cfg = resolve_config({
        "image_url": "https://example.com/a.png",
        "task": "vqa",
        "question": "What color is the sign?",
    })
    assert cfg.prompt_text == "What color is the sign?"


def test_openai_messages_accepted():
    cfg = resolve_config({
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": "https://example.com/a.png"}},
                    {"type": "text", "text": "Read the text."},
                ],
            }
        ]
    })
    assert cfg.is_chat
    assert cfg.messages[0]["role"] == "user"
    assert cfg.messages[0]["content"][0]["type"] == "image_url"


def test_data_url_image_is_accepted():
    cfg = resolve_config({
        "image_url": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+X5aUAAAAASUVORK5CYII=",
        "task": "ocr",
    })
    assert cfg.image_url.startswith("data:image/png")


def test_messages_ignore_helper_prompt():
    cfg = resolve_config({
        "messages": [{"role": "user", "content": "hello"}],
        "prompt": "this should be ignored",
        "task": "ocr",
    })
    assert any("ignored" in w for w in cfg.warnings)


def test_rejects_qwen25_and_disallowed_models():
    with pytest.raises(ConfigError, match="Research License"):
        resolve_config({"image_url": "https://example.com/a.png", "model_id": "Qwen/Qwen2.5-VL-3B-Instruct"})
    with pytest.raises(ConfigError, match="Thinking"):
        resolve_config({"image_url": "https://example.com/a.png", "model_id": "Qwen/Qwen3-VL-4B-Thinking"})
    with pytest.raises(ConfigError, match="32B|MoE"):
        resolve_config({"image_url": "https://example.com/a.png", "model_id": "Qwen/Qwen3-VL-32B-Instruct-FP8"})
    with pytest.raises(ConfigError, match="expected one of"):
        resolve_config({"image_url": "https://example.com/a.png", "model_id": "someone/random-vlm"})


def test_8b_gets_pinned_revision_and_warning():
    cfg = resolve_config({
        "image_url": "https://example.com/a.png",
        "model_id": "Qwen/Qwen3-VL-8B-Instruct",
    })
    assert cfg.model_revision == "0c351dd01ed87e9c1b53cbc748cba10e6187ff3b"
    assert any("8B" in w for w in cfg.warnings)


def test_2b_gets_pinned_revision():
    cfg = resolve_config({
        "image_url": "https://example.com/a.png",
        "model_id": "Qwen/Qwen3-VL-2B-Instruct",
    })
    assert cfg.model_revision == "89644892e4d85e24eaac8bacfd4f463576704203"


def test_model_alias_and_max_tokens_alias():
    cfg = resolve_config({
        "image_url": "https://example.com/a.png",
        "model": "Qwen/Qwen3-VL-4B-Instruct",
        "max_new_tokens": 64,
    })
    assert cfg.model_id == "Qwen/Qwen3-VL-4B-Instruct"
    assert cfg.max_tokens == 64


def test_input_overrides_env_and_preset(monkeypatch):
    monkeypatch.setenv("TASK", "document")
    monkeypatch.setenv("MAX_TOKENS", "1024")
    cfg = resolve_config({
        "image_url": "https://example.com/a.png",
        "task": "ocr",
        "max_tokens": 128,
    })
    assert cfg.task == "ocr"
    assert cfg.max_tokens == 128
    assert cfg.sources["task"] == "input"
    assert cfg.sources["max_tokens"] == "input"


def test_env_overrides_preset(monkeypatch):
    monkeypatch.setenv("TASK", "screenshot")
    cfg = resolve_config({"image_url": "https://example.com/a.png", "preset": "ocr"})
    assert cfg.task == "screenshot"
    assert cfg.sources["task"] == "env"


def test_rejects_secrets_in_input():
    with pytest.raises(ConfigError, match="secrets"):
        resolve_config({"image_url": "https://example.com/a.png", "hf_token": "hf_xxx"})
    with pytest.raises(ConfigError, match="secrets"):
        resolve_config({"image_url": "https://example.com/a.png", "api_key": "sk-xxx"})
    with pytest.raises(ConfigError, match="secrets"):
        resolve_config({"image_url": "https://example.com/a.png", "DASHSCOPE_API_KEY": "x"})


def test_redacts_upload_url_in_public_dict():
    cfg = resolve_config({
        "image_url": "https://example.com/a.png",
        "upload_url": "https://bucket.example/put?signature=supersecret",
    })
    pub = cfg.public_dict()
    assert pub["upload_url"] == "<presigned url>"
    assert "supersecret" not in str(pub)


def test_rejects_bad_urls():
    with pytest.raises(ConfigError, match="image_url"):
        resolve_config({"image_url": "ftp://example.com/a.png"})
    with pytest.raises(ConfigError, match="dataset_url"):
        resolve_config({"dataset_url": "not-a-url"})


def test_packaged_dataset_path_allowed():
    cfg = resolve_config({"dataset_url": "examples/datasets/tiny_docs.zip", "dry_run": True})
    assert cfg.dataset_url.endswith("tiny_docs.zip")
    assert cfg.is_batch


def test_caption_sidecar_fields_are_ignored_not_honored():
    cfg = resolve_config({
        "image_url": "https://example.com/a.png",
        "overwrite": True,
        "prepend": "trigger, ",
        "return_captions_in_response": True,
    })
    assert any("caption-worker" in w for w in cfg.warnings)
    assert "overwrite" not in cfg.values
    pub = cfg.public_dict()
    assert "sidecar" not in str(pub).lower()


def test_max_model_len_is_capped():
    with pytest.raises(ConfigError, match="max_model_len"):
        resolve_config({"image_url": "https://example.com/a.png", "max_model_len": 262144})


def test_min_pixels_cannot_exceed_max():
    with pytest.raises(ConfigError, match="min_pixels"):
        resolve_config({
            "image_url": "https://example.com/a.png",
            "min_pixels": 2000000,
            "max_pixels": 1000000,
        })


def test_multiple_images_in_one_message():
    cfg = resolve_config({
        "messages": [{
            "role": "user",
            "content": [
                {"type": "image_url", "image_url": {"url": "https://example.com/a.png"}},
                {"type": "image_url", "image_url": {"url": "https://example.com/b.png"}},
                {"type": "text", "text": "Compare the two pages."},
            ],
        }]
    })
    urls = [p["image_url"]["url"] for p in cfg.messages[0]["content"] if p["type"] == "image_url"]
    assert urls == ["https://example.com/a.png", "https://example.com/b.png"]
