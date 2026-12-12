# AGENTS.md

Instructions for coding agents working in `prilojject/runpod-gpt-sovits-trainer`.

## What this repo is

A Runpod Serverless worker (Hub listing, `type: serverless`) that trains GPT-SoVITS few-shot voices
(v2ProPlus default, also v2Pro and v5turbo LoRA) and returns a SoVITS `.pth` plus a GPT `.ckpt`.
It is not a UI, not a Pod template, and not an inference-only TTS API (that is `runpod-kokoro-tts`).

## Layout

- `handler.py` — Runpod entry point; orchestrates dataset → models → prep → SoVITS → GPT → delivery
- `src/config.py` — job input > env (Hub form) > preset > official version defaults; validation
- `src/dataset.py` — download/unpack (zip-slip safe), build the official `.list`
- `src/models.py` — public `lj1995/GPT-SoVITS` checkpoints (download at start, cache on `/runpod-volume`)
- `src/train.py` — headless wrapper of the official scripts as called from `webui.py` on the pinned SHA
- `src/outputs.py` — HF upload + model card, S3 (BUCKET_*), presigned PUT
- `src/secret_utils.py` — tokens from env only; log redaction
- `.runpod/hub.json`, `.runpod/tests.json`, `.runpod/icon.png` — Hub metadata, test, icon
- `examples/` — request bodies and `tiny_en.zip`
- `tests/` — unit tests (no GPU, no weight downloads)

## Local checks (no GPU, no paid cloud)

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt pyyaml requests
.venv/bin/pytest -q
```

Do not add tests that download model weights or call paid APIs.

## Secrets

- `HF_TOKEN` and `BUCKET_*` come from env / Runpod secrets only. The worker rejects tokens in job input — keep it that way.
- Never print tokens, presigned URLs or `.env` files in logs, README examples or issues.

## Conventions

- Never bake model weights into the image. Downloads go to the network volume cache when present (`/runpod-volume/gpt-sovits/models`).
- Clone GPT-SoVITS at the pinned SHA `6d51ffceafbf240145619af4c92408a6e54b7924`. Never a floating `main`, never the outdated June 2025 v2Pro tag. Record `git rev-parse HEAD` in `/opt/gpt-sovits.commit`.
- Copy branching, env vars and config templates from `webui.py` on that SHA. v2Pro* must run `2-get-sv.py`. v4/v5turbo must use `s2_train_v3_lora.py`.
- Official GPU dtype is `is_half=True` (fp16). Do not default to bf16. Keep `fp16_run` in the s2 config in sync with `is_half`.
- Do not start Gradio / `webui.py` / `api.py` inside the Serverless job.
- On one GPU, official `s2_train.py` already skips DDP (`n_gpus <= 1`). Do not wrap it in a Deepspeed or torchrun launcher.
- Validate the dataset before any GPU work.
- Keep `tests.json` to a single v2ProPlus / 1+1 epoch / en / `num_samples=0` job. Never add v5/v4, ASR or long epochs to the official Hub test.
- Public docs are English.

## Paid GPU jobs

- One worker max, short v2ProPlus 1+1 epoch config, timeouts set (`TRAIN_TIMEOUT_SECONDS` and endpoint `executionTimeout`).
- Budget about $5. Stop if spend approaches $3–4 with no result.
- Delete endpoints, pods, test templates and registry auths right after the test and verify nothing is left running.
- Training uses async `POST /run` with `policy.executionTimeout`; the 600 s default kills real jobs (cold start can download ~1.4 GiB).

## Releases

A GitHub release is required for the Hub to (re)index the repo. Bump `src/__init__.py` `__version__` and tag `vX.Y.Z`.
**`targetCommitish` must be `main`, never a SHA.** Hub clones with `git clone -b <targetCommitish>` and fails (exit 128) when the target is a commit SHA.
