"""Handler unit tests with TabbyAPI and weight downloads stubbed out."""

import handler
from src.models import ensure_weights, local_model_name
from src.outputs import choice_text


SMOKE = {
    "input": {
        "model_id": "turboderp/Qwen3-8B-exl3",
        "revision": "1fd66d10f8fbdf071a0ff35842a2d1bf0df94b45",
        "messages": [{"role": "user", "content": "Reply with the single word pong."}],
        "max_tokens": 16,
        "temperature": 0,
        "max_seq_len": 4096,
        "cache_size": 4096,
    }
}


def test_dry_run_does_not_need_gpu(monkeypatch):
    monkeypatch.delenv("HF_TOKEN", raising=False)
    job = {"input": {**SMOKE["input"], "dry_run": True}}
    out = handler.handler(job)
    assert out["refresh_worker"] is False
    assert out["status"] in {"ok", "completed"}
    assert out["config"]["model_id"] == "turboderp/Qwen3-8B-exl3"
    assert out["config"]["revision"] == "1fd66d10f8fbdf071a0ff35842a2d1bf0df94b45"
    assert out["config"]["max_seq_len"] == 4096
    assert out["config"]["cache_size"] == 4096
    assert "error" not in out or out.get("error") in {None, ""}
    dumped = str(out)
    assert "hf_" not in dumped.lower() or "hf_token" not in dumped.lower()


def test_invalid_input_returns_error():
    out = handler.handler({"input": {"messages": [], "api_key": "sk-leak"}})
    assert "error" in out
    assert out["refresh_worker"] is False
    assert "sk-leak" not in str(out)


def test_exl2_returns_error_without_starting():
    out = handler.handler({"input": {
        "model_id": "someone/model-exl2",
        "revision": "main",
        "messages": [{"role": "user", "content": "hi"}],
    }})
    assert "EXL2" in out["error"]
    assert out["refresh_worker"] is False


def test_handler_proxies_chat(monkeypatch, tmp_path):
    captured = {}

    class FakeServer:
        host = "127.0.0.1"
        port = 5000

        def start(self, timeout=180):
            return {"status": "healthy"}

        def load_model(self, **kwargs):
            captured["load"] = kwargs
            return {"status": "ok"}

        def chat_completions(self, body, timeout, stream):
            captured["body"] = body
            captured["stream"] = stream
            return {
                "id": "chatcmpl-test",
                "object": "chat.completion",
                "created": 0,
                "model": body["model"],
                "choices": [{
                    "index": 0,
                    "message": {"role": "assistant", "content": "pong"},
                    "finish_reason": "stop",
                }],
                "usage": {"prompt_tokens": 10, "completion_tokens": 1, "total_tokens": 11},
            }

        def completions(self, body, timeout, stream):
            raise AssertionError("chat job should not call /v1/completions")

    def fake_ensure(model_id, revision, token=None, progress=None, **kwargs):
        from src.models import WeightLocation
        dest = tmp_path / "model"
        dest.mkdir(parents=True, exist_ok=True)
        (dest / "config.json").write_text("{}")
        return WeightLocation(model_id, revision, str(dest), downloaded=False)

    monkeypatch.setattr(handler, "ensure_weights", fake_ensure)
    monkeypatch.setattr(handler, "write_tabby_config", lambda text: str(tmp_path / "config.yml"))
    monkeypatch.setattr(handler, "wait_until_ready", lambda *a, **k: {"status": "healthy"})
    monkeypatch.setattr(handler, "gpu_info", lambda: {"gpu": True, "name": "Fake GPU"})
    monkeypatch.setattr(handler, "_server", lambda: FakeServer())
    monkeypatch.setattr(handler, "has_volume", lambda: True)

    out = handler.handler(SMOKE)
    assert out["status"] == "completed"
    assert out["refresh_worker"] is False
    assert out["choices"][0]["message"]["content"] == "pong"
    assert out["usage"]["completion_tokens"] == 1
    assert captured["load"]["max_seq_len"] == 4096
    assert captured["load"]["cache_size"] == 4096
    assert captured["body"]["max_tokens"] == 16
    assert captured["body"]["temperature"] == 0
    assert captured["body"]["enable_thinking"] is False
    assert captured["body"]["messages"][0]["content"].endswith("pong.")
    assert "api_key" not in out
    assert out["config"]["host"] == "127.0.0.1"


def test_handler_proxies_completion(monkeypatch, tmp_path):
    class FakeServer:
        host = "127.0.0.1"
        port = 5000

        def start(self, timeout=180):
            return {"status": "healthy"}

        def load_model(self, **kwargs):
            return {"status": "ok"}

        def chat_completions(self, body, timeout, stream):
            raise AssertionError("completion job should not call chat")

        def completions(self, body, timeout, stream):
            return {
                "id": "cmpl-test",
                "object": "text_completion",
                "choices": [{"index": 0, "text": "pong", "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 5, "completion_tokens": 1, "total_tokens": 6},
            }

    def fake_ensure(model_id, revision, token=None, progress=None, **kwargs):
        from src.models import WeightLocation
        dest = tmp_path / "model"
        dest.mkdir(exist_ok=True)
        (dest / "config.json").write_text("{}")
        return WeightLocation(model_id, revision, str(dest), downloaded=False)

    monkeypatch.setattr(handler, "ensure_weights", fake_ensure)
    monkeypatch.setattr(handler, "write_tabby_config", lambda text: str(tmp_path / "config.yml"))
    monkeypatch.setattr(handler, "wait_until_ready", lambda *a, **k: {"status": "healthy"})
    monkeypatch.setattr(handler, "gpu_info", lambda: {"gpu": True, "name": "Fake GPU"})
    monkeypatch.setattr(handler, "has_volume", lambda: True)
    monkeypatch.setattr(handler, "_server", lambda: FakeServer())

    out = handler.handler({"input": {
        "prompt": "Reply with the single word pong.\n",
        "max_tokens": 16,
        "temperature": 0,
        "max_seq_len": 4096,
        "cache_size": 4096,
    }})
    assert out["status"] == "completed"
    assert choice_text(out) == "pong" or out["choices"][0]["text"] == "pong"


def test_ensure_weights_uses_injected_downloader(tmp_path):
    seen = {}

    def dl(**kwargs):
        seen.update(kwargs)
        dest = kwargs["local_dir"]
        os_makedirs = __import__("os")
        os_makedirs.makedirs(dest, exist_ok=True)
        open(__import__("os").path.join(dest, "config.json"), "w").write("{}")
        return dest

    loc = ensure_weights(
        "turboderp/Qwen3-8B-exl3",
        "4.0bpw",
        downloader=dl,
        root=str(tmp_path),
    )
    assert seen["repo_id"] == "turboderp/Qwen3-8B-exl3"
    assert seen["revision"] == "1fd66d10f8fbdf071a0ff35842a2d1bf0df94b45"
    assert loc.downloaded is True
    assert "config.json" in __import__("os").listdir(loc.path)
    # Second call reuses the cache and does not download again.
    loc2 = ensure_weights(
        "turboderp/Qwen3-8B-exl3",
        "1fd66d10f8fbdf071a0ff35842a2d1bf0df94b45",
        downloader=lambda **k: (_ for _ in ()).throw(AssertionError("should not download")),
        root=str(tmp_path),
    )
    assert loc2.downloaded is False
    assert local_model_name("turboderp/Qwen3-8B-exl3", loc.revision).startswith("turboderp__Qwen3-8B-exl3")


def test_reasoning_only_is_not_an_empty_error(monkeypatch, tmp_path):
    class FakeServer:
        host = "127.0.0.1"
        port = 5000
        def start(self, timeout=180):
            return {"status": "healthy"}
        def load_model(self, **kwargs):
            return {"status": "ok"}
        def chat_completions(self, body, timeout, stream):
            return {
                "id": "chatcmpl-think",
                "object": "chat.completion",
                "choices": [{
                    "index": 0,
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "reasoning_content": "The user asked for pong.",
                    },
                    "finish_reason": "length",
                }],
                "usage": {"prompt_tokens": 10, "completion_tokens": 16, "total_tokens": 26},
            }
        def completions(self, body, timeout, stream):
            raise AssertionError("not a completion")

    def fake_ensure(model_id, revision, token=None, progress=None, **kwargs):
        from src.models import WeightLocation
        dest = tmp_path / "model"
        dest.mkdir(exist_ok=True)
        (dest / "config.json").write_text("{}")
        return WeightLocation(model_id, revision, str(dest), downloaded=False)

    monkeypatch.setattr(handler, "ensure_weights", fake_ensure)
    monkeypatch.setattr(handler, "write_tabby_config", lambda text: str(tmp_path / "config.yml"))
    monkeypatch.setattr(handler, "wait_until_ready", lambda *a, **k: {"status": "healthy"})
    monkeypatch.setattr(handler, "gpu_info", lambda: {"gpu": True, "name": "Fake GPU"})
    monkeypatch.setattr(handler, "has_volume", lambda: True)
    monkeypatch.setattr(handler, "_server", lambda: FakeServer())

    out = handler.handler(SMOKE)
    assert out["status"] == "completed"
    assert "error" not in out
    assert any("reasoning_content" in w for w in out["warnings"])
