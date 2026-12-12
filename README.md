# Qwen3-VL Document / OCR API

Headless [Runpod](https://www.runpod.io/) Serverless worker that serves official **Qwen3-VL-4B-Instruct** (bfloat16) through **vLLM** as an **OpenAI-compatible** `chat.completions` API. Send a document, a screenshot, or a question about an image; get text back. Batch a zip of pages and get a JSON manifest per file.

This is **not** [`prilojject/runpod-qwen-vl-caption`](https://github.com/prilojject/runpod-qwen-vl-caption). That listing writes kohya-style sidecar `.txt` captions plus `captions.json` for LoRA / diffusion datasets. This listing is a general VLM endpoint (OCR, document parsing, VQA, screenshots) for OpenAI-style clients. It is also **not** the generic [`runpod-workers/worker-vllm`](https://github.com/runpod-workers/worker-vllm) “any model” template.

Weights are **not** baked into the image. The default 4B Instruct checkpoint is public Apache-2.0 (~8.27 GiB) and is cached on a network volume at `/runpod-volume/qwen3-vl-api/models` when one is attached. `refresh_worker` is **false**, so the vLLM process stays in memory across jobs.

## What you send / what you get

**Single request** — either a short helper or a full OpenAI `messages` array:

```json
{
  "input": {
    "image_url": "https://example.com/page.png",
    "task": "ocr",
    "greedy": true,
    "max_tokens": 256
  }
}
```

```json
{
  "input": {
    "messages": [
      {
        "role": "user",
        "content": [
          {"type": "image_url", "image_url": {"url": "data:image/png;base64,..."}},
          {"type": "text", "text": "What does the sign say?"}
        ]
      }
    ],
    "max_tokens": 256,
    "temperature": 0
  }
}
```

The job output is an OpenAI-style body: `choices[0].message.content`, `model`, `usage`, plus worker metadata (`status`, `config`, `warnings`). The `model` field is the actual checkpoint id (default `Qwen/Qwen3-VL-4B-Instruct`).

**Batch** — a zip (or a list of image URLs) plus a shared prompt / task:

```json
{
  "input": {
    "dataset_url": "https://example.com/pages.zip",
    "task": "ocr",
    "greedy": true,
    "run_name": "my-batch"
  }
}
```

You get `results[]` as `{file, text, usage}` and a `results.json` artifact (on the volume, or uploaded to HF / a presigned PUT if configured). Sidecar `.txt` files are **not** the contract.

Helper `task` presets (ignored when you send `messages`; a custom `prompt` always wins):

| task | default user text |
|---|---|
| `ocr` | `Read all the text in the image.` (official Qwen3-VL example) |
| `document` | extract / transcribe the page, keep structure |
| `vqa` | your `question` |
| `screenshot` | describe the UI and transcribe important on-screen text |
| `custom` | requires `prompt` |

Several images in one message are supported. HTTP(s) and `data:` image URLs are supported. PDFs in a zip are rendered to page images with `pypdfium2` (should-path). `video_url` is accepted and passed to vLLM (should-path, not used in smoke tests).

## Default model and hardware

| | Default v1 |
|---|---|
| Model | `Qwen/Qwen3-VL-4B-Instruct` |
| Weights revision | `ebb281ec70b05090aa6165b016eac8ec08e71b17` |
| Dtype | **bfloat16** (native). Not fp16. |
| Size | ~8.27 GiB of shards; whole snapshot ~8.28 GiB. No Hugging Face token required. |
| GPU | RTX 4090 24 GB (and other 24 GB+ cards listed in `.runpod/hub.json`) |
| Server | vLLM **0.34.0** (`--tensor-parallel-size 1 --mm-encoder-tp-mode data --max-model-len 16384 --gpu-memory-utilization 0.90`) |
| Pixel budget | `max_pixels=1280*32*32` (1,310,720), `min_pixels=256*32*32` (262,144). This is the official README budget. The processor default of 16.7M pixels is **not** used. |
| Context | `--max-model-len 16384`. The native 256K window is not enabled on 24 GB. |

Optional Instruct sizes: **2B** and **8B**. 8B is tight on 24 GB if you raise the context or the pixel cap; it is not the default and not used for smoke tests. Thinking checkpoints, 32B-FP8, and MoE (30B-A3B / 235B) are out of v1.

Qwen3-VL code is pinned to commit `96588727e44c78b25ba03ea03b8e12f7e64fd0da` of [QwenLM/Qwen3-VL](https://github.com/QwenLM/Qwen3-VL) (no upstream tags). `qwen-vl-utils==0.0.14`. Image resizing is applied **once**, through the official processor (`mm_processor_kwargs`), not also through `qwen-vl-utils`.

vLLM 0.34.0 official wheels are **CUDA 13.0** + torch 2.14.0 and need a host driver that supports CUDA 13 (580+). The image does not upgrade torch after vLLM is installed.

## Image

The published runtime image is `ghcr.io/prilojject/runpod-qwen3-vl-api:v1.0.0` (`sha256:cd7f6cf3c7bed248d364f61bb20f87422e563611d3d5ae8da1a43ad90a439752`). It is the official `vllm/vllm-openai:v0.34.0` image plus this worker (`qwen-vl-utils==0.0.14`). Weights are not baked in.

Runpod Hub builds from the thin `.runpod/Dockerfile`, which pins that digest. GitHub releases of this repository must use `targetCommitish=main`.

The image needs a host driver that supports CUDA 13 (580+). `torch 2.14.0+cu130` and the official v0.34.0 `TORCH_CUDA_ARCH_LIST` include `sm_120`, so Blackwell is not excluded for architecture reasons. Undersized RTX PRO 6000 Blackwell Server Edition MIG slices (`1g.24gb`, `2g.48gb`) stay off the default `gpuIds` list because they are too small, not because of missing kernels.

## Licenses

- **This worker:** MIT (see `LICENSE`).
- **Qwen3-VL code, vLLM, qwen-vl-utils, and the 2B/4B/8B Instruct weights:** Apache-2.0. Copyright © Alibaba Cloud / the Qwen team. The weight repositories do not ship a `LICENSE` file; the Apache-2.0 text is included here as `LICENSE.upstream`. See `NOTICE`.
- Do **not** drop in **Qwen2.5-VL-3B**. That checkpoint uses the Qwen Research License (non-commercial).

## FAQ

**Is this the LoRA captioner?** No. Use `runpod-qwen-vl-caption` if you want sidecar `.txt` files next to training images. This worker returns chat.completions (and a batch JSON manifest).

**Do I need a Hugging Face token?** Not for the default 4B Instruct weights (public, `gated: false`). A token is only needed if you set `hf_repo_id` / `HF_OUTPUT_REPO` to upload batch results.

**Can I send API keys in the job input?** No. Tokens belong in Runpod secrets / environment variables. The worker rejects `hf_token`, `api_key`, `authorization`, and similar keys in the job input.

**Why is my 4090 running out of memory on a document?** Keep `max_model_len` at 16384 (or lower) and keep the official pixel budget. Do not raise either to the native 256K / 16.7M defaults.

**Is Gradio included?** No. There is no web demo and no DashScope client. The only runtime is vLLM plus this handler.

**How do I dry-run without a GPU?**

```bash
python handler.py --test_input '{"input":{"dry_run":true,"dataset_url":"examples/datasets/tiny_docs.zip","task":"ocr"}}'
```

## Development

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt Pillow requests huggingface_hub
pytest -q
```

GPU smoke (RTX 4090, budget ≤ $5, max workers 1, delete the endpoint/pod afterwards) is documented in `scripts/smoke_test.py`. Do not run it unless you have explicit approval to spend GPU time.

Hub releases of this repository must use `targetCommitish=main` (not a SHA).
