import logging

from src.outputs import build_result, strip_secrets
from src.secret_utils import RedactFilter, redact


def test_redact_replaces_hf_token(monkeypatch):
    monkeypatch.setenv("HF_TOKEN", "hf_supersecret_token_value")
    monkeypatch.delenv("RUNPOD_API_KEY", raising=False)
    text = redact("failed with token hf_supersecret_token_value trailing")
    assert "hf_supersecret_token_value" not in text
    assert "***" in text


def test_log_filter_redacts(monkeypatch):
    monkeypatch.setenv("HF_TOKEN", "hf_supersecret_token_value")
    rec = logging.LogRecord(
        "test-tabby-redact", logging.INFO, __file__, 1,
        "tok=hf_supersecret_token_value", (), None,
    )
    assert RedactFilter().filter(rec) is True
    assert "hf_supersecret_token_value" not in rec.getMessage()


def test_build_result_strips_secret_keys():
    raw = {
        "id": "chatcmpl-1",
        "choices": [{"index": 0, "message": {"role": "assistant", "content": "pong"}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 8, "completion_tokens": 1, "total_tokens": 9},
        "api_key": "should-never-appear",
        "hf_token": "hf_also_secret_value11",
    }
    result = build_result(
        openai_body=raw,
        config={"model_id": "turboderp/Qwen3-8B-exl3", "revision": "1fd66d10", "hf_token": "nope"},
        worker_version="1.0.0",
        gpu={"gpu": False},
        started=0,
        warnings=[],
    )
    dumped = str(result)
    assert "should-never-appear" not in dumped
    assert "hf_also_secret_value11" not in dumped
    assert "nope" not in result["config"].values()
    assert result["refresh_worker"] is False
    assert result["choices"][0]["message"]["content"] == "pong"
    assert "api_key" not in result
    assert "hf_token" not in result["config"]
