# FramePack F1 Image-to-Video for Runpod Serverless

Headless [FramePack](https://github.com/lllyasviel/FramePack) worker for [Runpod Hub](https://www.runpod.io/hub). Send a start image and a short motion prompt; get a **30 fps MP4**. The default path is official **FramePack-F1** (forward-only, anti-drifting), which is how a 13B-class I2V model is meant to run on a regular RTX 4090.

This is **not** a Gradio / Pod WebUI template, **not** a training worker, and **not** text-to-video. FramePack-P1 is not in the upstream repository and is not offered here.

Upstream code is pinned to [`97fe5dbe06ac1f337ece08935b1076a35eefeeb9`](https://github.com/lllyasviel/FramePack/commit/97fe5dbe06ac1f337ece08935b1076a35eefeeb9) (do not use the `windows` tag — that is a Windows package from April 2025 and predates F1). The official `worker()` from `demo_gradio_f1.py` (and optionally `demo_gradio.py`) is wrapped headlessly; Gradio is not installed and is never started.

## What you send

Job input (highest priority), then Hub form env vars, then defaults.

| Field | Default | Notes |
|---|---|---|
| `image_url` | (required) | HTTPS URL of the start image. A zip containing one image also works (`image_zip_url`). |
| `prompt` | motion-focused sentence | e.g. *The camera slowly moves forward, light clouds drift across the sky.* |
| `variant` | `f1` | `original` selects the older inverted I2V path. |
| `total_second_length` | `5` | Official GUI default. Smoke tests use **1**. v1 is intended for 1–10 s. |
| `steps` | `25` | Official default; the author recommends leaving this unchanged. |
| `use_teacache` | `true` | Official GUI default and the smoke-test setting. **TeaCache is not lossless** — turn it off when you care about quality. |
| `seed` | `31337` | Official GUI default. |
| `gs` / `cfg` / `rs` | `10.0` / `1.0` / `0.0` | Official distilled guidance / hidden CFG / hidden rescale. |
| `gpu_memory_preservation` | `6` | Official low-VRAM reserve (GB). |
| `mp4_crf` | `16` | Official `save_bcthw_as_mp4` default. |
| `upload_url` / `hf_repo_id` | | Presigned PUT or Hugging Face upload. |
| `return_video_in_response` | `true` | Fine for a 1 s smoke clip. Do not inline a minute-long base64 MP4. |
| `run_name` | job id | Output folder name under the volume. |

Tokens (`hf_token`, `api_key`, …) are **rejected** in the job input. Use Runpod secrets / env. Default weight repos are public (`gated: false`); `HF_TOKEN` is not required unless you upload to Hugging Face.

## What you get

```json
{
  "status": "completed",
  "worker_version": "1.0.0",
  "gpu": {"gpu": true, "name": "NVIDIA GeForce RTX 4090"},
  "config": {
    "variant": "f1",
    "transformer_id": "lllyasviel/FramePack_F1_I2V_HY_20250503",
    "transformer_revision": "ab239828e0b384fed75580f186f078717d4020f7",
    "transformer_dtype": "bfloat16",
    "total_second_length": 1,
    "steps": 25,
    "use_teacache": true,
    "seed": 31337
  },
  "artifacts": {
    "mp4_path": "/runpod-volume/framepack/runs/<run_name>/<run_name>.mp4",
    "duration_seconds": 1.1,
    "fps": 30,
    "frames": 33,
    "size_bytes": 123456
  },
  "warnings": [],
  "elapsed_seconds": 180.0,
  "refresh_worker": false
}
```

The MP4 is 30 fps. Without a network volume, a presigned PUT, a bucket, or an HF repo, the file disappears when the worker stops.

## F1 vs original

| | FramePack-F1 (default) | Original inverted I2V |
|---|---|---|
| Official script | `demo_gradio_f1.py` | `demo_gradio.py` |
| Weights | `lllyasviel/FramePack_F1_I2V_HY_20250503` | `lllyasviel/FramePackI2V_HY` |
| Sampling | forward-only, anti-drifting | inverted: the ending is drawn before the beginning |
| Transformer size | 23.981 GiB, bfloat16 | same size, bfloat16 |

F1 is the current official I2V release and is what the Hub smoke test runs. `variant=original` is supported, not the default, and not the paid smoke path.

## Weights, disk and VRAM

Useful F1 weights are about **39.9 GiB** when unused folders are skipped:

- F1 transformer `lllyasviel/FramePack_F1_I2V_HY_20250503` @ `ab239828e0b384fed75580f186f078717d4020f7` (23.981 GiB, **bfloat16**)
- From `hunyuanvideo-community/HunyuanVideo` @ `e8c2aaa66fe3742a32c11a6766aecbf07c56e773` only `text_encoder` / `text_encoder_2` / `tokenizer` / `tokenizer_2` / `vae` (fp16). The unused `transformer/` folder (~24 GiB) is **not** downloaded.
- From `lllyasviel/flux_redux_bfl` @ `45b801affc54ff2af4e5daf1b282e0921901db87` only `feature_extractor` + `image_encoder` (SigLIP Vision, fp16). The `image_embedder` (FLUX.1-Redux) is **not** downloaded.

Weights are **not baked** into the image. Cache them on a network volume at `/runpod-volume/framepack/models` (`HF_HOME` points there). `containerDiskInGb` is **80**. `refresh_worker` is **false** so the stack stays in memory across jobs. A cold start without a volume cache will download ~40 GiB again.

Official hardware note: NVIDIA RTX 30/40/50 with fp16 and bf16, minimum **6 GB**. The official high-VRAM path is `free_mem_gb > 60`. A 4090 (24 GB) and a 48 GB card always use the official **low-VRAM** offload path (`DynamicSwapInstaller`, VAE slicing/tiling, `gpu_memory_preservation=6`). Do not force the high-VRAM path on 24 GB — it will OOM. The author quotes about 2.5 s/frame without TeaCache and 1.5 s/frame with TeaCache on a 4090.

The upstream environment is **Python 3.10** and **PyTorch cu126** (`diffusers==0.33.1`, `transformers==4.46.2`); the root `Dockerfile` builds exactly that. SageAttention / xformers / flash-attn are not installed; attention runs on PyTorch SDPA.

**Blackwell (since v1.0.1):** torch 2.6.0+cu126 has kernels only up to sm_90, so the v1.0.0 Hub test failed on a Blackwell fallback GPU with `CUDA error: no kernel image is available for execution on the device`. The Hub image (`.runpod/Dockerfile`) now takes the smoke-tested image and swaps in **torch 2.7.1+cu128** (torchvision 0.22.1, torchaudio 2.7.1), which adds sm_100 / sm_120 kernels; all other pins are unchanged and the build asserts that. Because cu128 wheels want a CUDA 12.8+ driver, `allowedCudaVersions` is now 12.8–13.4. The full 13B-class F1 generate has been measured on an RTX 4090 with torch 2.6 only; on torch 2.7.1 and on Blackwell cards it is covered only by the Hub's own test, not by a separate smoke.

## Smoke test

One cheap Hub test (`framepack_f1_1s_smoke` in `.runpod/tests.json`): F1, **1 second**, 25 steps, TeaCache on, seed 31337, a single public-domain NASA still (`examples/images/pd_smoke.jpg` — not the official README demo frames). Timeout 30 minutes, GPU RTX 4090, budget ≤ $5. Attach a volume cache; most of the wall time on a cold start is the ~40 GiB download, not the 1-section generate.

Success: a non-empty MP4 with real frames and a duration around 1 s (one latent section). Not a black file.

## Licenses

- **Worker code in this repository:** MIT (see `LICENSE`). That license does not cover upstream source or the weights.
- **FramePack code** (`lllyasviel/FramePack`, including `diffusers_helper/*` and official `worker()`): Apache-2.0, © Lvmin Zhang / lllyasviel. Copy at `LICENSE.upstream`.
- **Video weights:** **Tencent Hunyuan Community License Agreement**, Copyright © 2024 Tencent. All Rights Reserved. Copy at `LICENSE.hunyuan`. The lllyasviel transformer cards have no license field — do not treat that as public domain or Apache-2.0. Official Tencent terms include:
  - Territory **excluding the EU, the United Kingdom and South Korea**;
  - a **100 million MAU** threshold (above that, you need a separate license from Tencent);
  - Acceptable Use Policy;
  - a ban on using the works or their outputs to improve other AI models (except Hunyuan / Model Derivatives);
  - an obligation to pass a copy of the Agreement and the restrictions in §§5(a)–5(b) to recipients.
  This Serverless endpoint is a Hosted Service under that Agreement. We are not lawyers; this README is not legal advice.
- **SigLIP / Flux mirror:** official code loads SigLIP Vision from `lllyasviel/flux_redux_bfl`, described as a mirror of gated `black-forest-labs/FLUX.1-Redux-dev`. This worker downloads only the SigLIP subfolders and does not ship Redux embedder weights. Default repos are `gated: false`; no HF token is required.

**Powered by Tencent Hunyuan.**

See `NOTICE` for the full attribution.

## FAQ

**Why is the first job so slow?** A cold start may download ~39.9 GiB. Attach a network volume and keep `refresh_worker=false`.

**Can I run this in the EU, UK or South Korea?** The Tencent Hunyuan Community License is limited to a Territory that excludes those regions. Read `LICENSE.hunyuan` and get your own legal advice.

**Why is the video slightly different with TeaCache?** TeaCache is a speed/quality tradeoff, not lossless. The official GUI default is on; turn it off for quality.

**Where is text-to-video / P1?** It is not in the official repository. This worker does not invent it.

**Can I open a Gradio UI?** No. This is a headless Serverless handler.

**Do I need an HF token?** Not for the default public weights. Only for uploading the MP4 to a Hugging Face repo.

## Development

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
pytest -q
```

Unit tests do not download the 40 GiB stack and do not need a GPU. Do not pin a GitHub *release* of this repo to a commit SHA (`git clone -b <sha>` breaks Runpod Hub); use `targetCommitish=main`.
