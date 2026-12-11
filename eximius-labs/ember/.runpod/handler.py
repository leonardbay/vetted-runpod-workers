"""Runpod Serverless handler: thermal-infrared image and caption embeddings from Ember.

Ember is a thermal sense pack on fusion-embedding-2 — the same frozen base, one extra
modality. Thermal images and their captions land in a shared L2-normalized space (the raw
LLM hidden dim). The model loads lazily on the first request (warmed in the background at
boot); weights download on first load. Response follows the OpenAI embeddings shape.

Request (thermal): {"input": {"thermal": "<https url | data-uri | base64>"}}   ('image' also works)
Request (text):    {"input": {"text": "a person crossing a dark road"}}         (list of strings also works, 'input' too)
Response:          {"object": "list", "model": "EximiusLabs/fusion-embedding-2-ember",
                    "dim": D, "data": [{"object": "embedding", "index": i, "embedding": [...]}]}
"""
import os
import threading

import numpy as np
import runpod

FE2_REPO = os.environ.get("FE2_REPO", "EximiusLabs/fusion-embedding-2-2b-preview")
FE2_REVISION = os.environ.get("FE2_REVISION") or None
PACK_REPO = os.environ.get("PACK_REPO", "EximiusLabs/fusion-embedding-2-ember")
PACK_REVISION = os.environ.get("PACK_REVISION", "main")
MODEL_NAME = "EximiusLabs/fusion-embedding-2-ember"

_model = None
_model_lock = threading.Lock()


def _get_model():
    # Double-checked lock: the background warm thread and the first request can both call this.
    # Loading a transformers model onto CUDA from two threads at once can deadlock, so serialize.
    global _model
    if _model is None:
        with _model_lock:
            if _model is None:
                from fusion_embedding import EmberEmbedder
                _model = EmberEmbedder.from_pretrained(
                    fe2_repo=FE2_REPO, pack_repo=PACK_REPO, device="cuda",
                    revision=FE2_REVISION, pack_revision=PACK_REVISION,
                )
    return _model


def _load_bytes(spec):
    """spec: an http(s) URL, a data: URI, or raw base64 -> bytes."""
    import base64

    if isinstance(spec, (bytes, bytearray)):
        return bytes(spec)
    if spec.startswith(("http://", "https://")):
        import urllib.request
        req = urllib.request.Request(spec, headers={"User-Agent": "ember-embedding-worker"})
        return urllib.request.urlopen(req, timeout=30).read()
    if spec.startswith("data:"):
        spec = spec.split(",", 1)[1]
    return base64.b64decode(spec)


def handler(event):
    job_input = event.get("input") or {}
    # Tolerate a nested {"input": {...}} envelope (some callers / test harnesses double-wrap).
    if (isinstance(job_input.get("input"), dict)
            and not any(k in job_input for k in ("thermal", "image", "text"))):
        job_input = job_input["input"]
    thermal = job_input.get("thermal", job_input.get("image"))   # 'image' accepted as alias
    text = job_input.get("text", job_input.get("input"))         # 'input' kept for back-compat
    try:
        model = _get_model()
    except Exception as e:  # noqa: BLE001
        return {"error": f"model load failed: {e}"}
    try:
        if thermal is not None:
            import io

            from PIL import Image
            img = Image.open(io.BytesIO(_load_bytes(thermal)))
            vec = model.embed_thermal(img).numpy()
            data = [{"object": "embedding", "index": 0, "embedding": vec.tolist()}]
        elif text is not None:
            texts = text if isinstance(text, list) else [text]
            vecs = np.vstack([model.embed_text(t).numpy() for t in texts])
            data = [{"object": "embedding", "index": i, "embedding": vecs[i].tolist()}
                    for i in range(len(texts))]
        else:
            return {"error": "provide 'thermal' (or 'image') as url / data-uri / base64, "
                             "or 'text' (string or list)"}
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)}
    return {"object": "list", "model": MODEL_NAME, "dim": len(data[0]["embedding"]), "data": data}


def _safe_warm():
    try:
        _get_model()
    except Exception:  # noqa: BLE001
        pass


if __name__ == "__main__":
    # Warm the model in the background so it is ready (or nearly so) by the time the first
    # job arrives, without blocking worker readiness. Weights download on first load, so this
    # hides the download behind boot. _get_model() is lock-guarded, so a request that arrives
    # mid-warm waits for the same load instead of racing a second one.
    threading.Thread(target=_safe_warm, daemon=True).start()
    runpod.serverless.start({"handler": handler})
