# Local build progress (Coder 2)

- Repository initialized locally at `/workspace/runpod-qwen3-vl-api`. No remotes, no push, no Hub release.
- Unit tests: 51 passed (handler mocked, zip-slip, OpenAI messages, data-URLs, presets, secrets, hub.json).
- Local dry-run (no GPU): packaged `tiny_docs.zip` (3 images) + Hub HEAD for `Qwen/Qwen3-VL-4B-Instruct@ebb281ec70b05090aa6165b016eac8ec08e71b17` — reachable, `gated: false`, 8.27 GiB.
- Dockerfile statically validated; CUDA 13.0.1 runtime tag exists on Docker Hub (needed for vLLM 0.34.0 wheels). Full image was not built here: Docker root is on `/workspace` (~28 GiB free), which is tight for a vLLM image.
- GPU smoke is prepared in `scripts/smoke_test.py` and needs a Runpod 4090 job (budget ≤ $5, max workers 1, delete afterwards).
