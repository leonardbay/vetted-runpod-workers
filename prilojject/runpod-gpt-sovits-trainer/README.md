# GPT-SoVITS Voice Cloning Trainer — Runpod Serverless worker

Train a **few-shot GPT-SoVITS** voice — GPT + SoVITS, from about a minute of clean speech — on a
**Runpod Serverless** GPU with [RVC-Boss/GPT-SoVITS](https://github.com/RVC-Boss/GPT-SoVITS)
(pinned at `6d51ffceafbf240145619af4c92408a6e54b7924`). You send a URL to a zip of short
wav/flac/mp3 clips (official `.list` file or same-name `.txt` captions); you get back a **SoVITS `.pth`**
and a **GPT `.ckpt`** on your Hugging Face repo, S3 bucket, presigned URL or network volume.
No Pod, no Gradio WebUI in the worker, pay per second of training.

This is a **training** worker. It does not replace [Kokoro TTS](https://github.com/prilojject/runpod-kokoro-tts),
which is inference-only and does not clone a new voice.

Useful search terms: *train GPT-SoVITS on Runpod serverless*, *v2ProPlus voice cloning API*,
*GPT-SoVITS v5turbo LoRA trainer*, *few-shot TTS fine-tune Runpod Hub*.

<!-- The badge and Hub URL go live after Runpod reviews the listing. -->
[![Runpod](https://api.runpod.io/badge/prilojject/runpod-gpt-sovits-trainer)](https://console.runpod.io/hub/prilojject/runpod-gpt-sovits-trainer)

**Deploy on Runpod Hub:** [console.runpod.io/hub/prilojject/runpod-gpt-sovits-trainer](https://console.runpod.io/hub/prilojject/runpod-gpt-sovits-trainer)

> **Listing status:** pending submission — paste the live Hub URL here once moderation approves the repo.

Source: [github.com/prilojject/runpod-gpt-sovits-trainer](https://github.com/prilojject/runpod-gpt-sovits-trainer) (MIT).
Upstream GPT-SoVITS is also MIT, © 2024 RVC-Boss.
For agents: [llms.txt](./llms.txt) · [AGENTS.md](./AGENTS.md) · [openapi.yaml](./openapi.yaml) · [CITATION.cff](./CITATION.cff)

---

## What you send / what you get

**You send** (job `input`; defaults can come from the Hub deploy form):

| Field | Example | Notes |
|---|---|---|
| `version` | `v2ProPlus` (default) | Also `v2Pro`, `v5turbo` (SoVITS LoRA), `v4` (LoRA). |
| `dataset_url` | `https://.../voice.zip` | `.zip` or `.tar(.gz)` of wav/flac/mp3 clips, plus a `.list` or same-name `.txt` captions. |
| `language` | `en` | Caption language: `zh`, `ja`, `en`, `ko`, `yue`. Inference can be cross-lingual. |
| `speaker_name` | `zxowl` | Written into the official `.list` file. |
| `train_stages` | `both` | Official order is SoVITS then GPT. Or `sovits` / `gpt` alone. |
| `sovits_epochs`, `gpt_epochs` | `8`, `15` | Official defaults. `2` / `15` for v4/v5turbo. Use `1` / `1` for a smoke test. |
| `lora_rank` | `32` | Only for v4 / v5turbo. |
| `hf_repo_id` | `your-name/my-voice` | Upload weights + model card (needs `HF_TOKEN` with write access). |
| `upload_url` | presigned `PUT` URL | The SoVITS `.pth` is `PUT` there. |
| `num_samples` | `0` (default) | Optional short inference sample after training. |
| `dry_run` | `true` | Validate the dataset and check that pretrained URLs are reachable. No GPU work. |

**You get** (job `output`, trimmed):

```json
{
  "status": "completed",
  "gpu": {"gpu": "NVIDIA GeForce RTX 4090", "vram_gb": 23.5},
  "training": {"stages": "both", "sovits_epochs": 8, "gpt_epochs": 15},
  "artifacts": {
    "sovits_file": "zxowl_v2ProPlus.pth",
    "gpt_file": "zxowl_v2ProPlus.ckpt",
    "hf_repo_url": "https://huggingface.co/your-name/zxowl-gsv-v2proplus",
    "sovits_volume_path": "/runpod-volume/gpt-sovits/runs/<run_name>/..."
  },
  "dataset": {"clips_used": 12, "total_seconds": 64.2, "language": "en"}
}
```

Load the two files in the official GPT-SoVITS WebUI (pick the same version) or with
`GPT_SoVITS/inference_cli.py`. The model card that ships with the weights spells out the commands.

> **Deliver the weights somewhere.** Serverless workers are ephemeral. Set at least one of: a network volume
> (files land in `/runpod-volume/gpt-sovits/runs/<run_name>/`), `hf_repo_id` + `HF_TOKEN`, `upload_url`, or the
> `BUCKET_*` env vars. Without them the response carries a warning.

Always use async `POST /run` and raise `policy.executionTimeout` — the 600 s default is too short
(a cold start may download ~1.4 GiB for the default v2ProPlus stack).

## Versions

| `version` | SoVITS training | VRAM (official) | Notes |
|---|---|---|---|
| `v2ProPlus` **(default)** | Full fine-tune (`s2_train.py`) | Comfortable on 24 GB | Best documented fine-tune; needs SV embeddings (`2-get-sv.py`). Public weights, no token, ≈ 1.4 GiB. |
| `v2Pro` | Full fine-tune | Slightly less than Plus | Same recipe, same SV step. |
| `v5turbo` | SoVITS **LoRA** (`s2_train_v3_lora.py`) | ~8 GB for LoRA | Current SOTA inference (4 steps). Official SoVITS default is **2** epochs (do not over-train). |
| `v4` | SoVITS LoRA | ~8 GB | Supported; same LoRA trainer as v5turbo. |

v1, plain v2, v3 and `v5dev` are out of scope for this worker. Full (non-LoRA) fine-tunes of v3/v4/v5 are also out of scope.

Official few-shot advice is **about one minute of clean speech**, clips preferably **2–15 s**, no background music.
Languages for captions: **zh, ja, en, ko, yue**. A dataset can be in one language; inference can be in another.

## Dataset format

Official `.list` (one line per clip):

```
wav_path|speaker_name|language|text
```

Example: `wavs/001.wav|zxowl|en|I like playing chess on Sunday mornings.`

A convenient zip if you would rather not write the `.list` yourself (the handler builds it):

```
voice.zip
  wavs/001.wav
  wavs/001.txt          # same basename, the transcript
  wavs/002.wav
  wavs/002.txt
```

Audio is resampled to 32 kHz inside the official scripts. Put captions in the archive — this worker
does not run ASR (Whisper / FunASR) in v1.

A tiny English example used by the Hub smoke test lives at
[`examples/datasets/tiny_en.zip`](./examples/datasets/tiny_en.zip) (espeak-ng synthesis, not a recorded voice).

## How it runs

The worker is a headless wrapper around the same official scripts the WebUI calls, in the same order:

1. `1-get-text.py` → `2-get-hubert-wav32k.py` → (v2Pro* only) `2-get-sv.py` → `3-get-semantic.py`
2. SoVITS: `s2_train.py` (v2Pro*) or `s2_train_v3_lora.py` (v4 / v5turbo)
3. GPT: `s1_train.py`

`is_half=True` (fp16) on GPU, matching the official default. Weights are **not** baked into the image;
they are downloaded from [`lj1995/GPT-SoVITS`](https://huggingface.co/lj1995/GPT-SoVITS) (public, no token)
and cached under `/runpod-volume/gpt-sovits/models/` when a network volume is attached.
`containerDiskInGb` is 80. Every job ends with `refresh_worker: true`.

## FAQ

**Is this Kokoro?** No. [runpod-kokoro-tts](https://github.com/prilojject/runpod-kokoro-tts) is an
OpenAI-compatible TTS inference API with a fixed set of voices. This worker **trains** a new GPT-SoVITS
voice from your clips.

**Do I need a Hugging Face token?** Not for the default v2ProPlus / v2Pro / v5turbo / v4 stacks.
You only need `HF_TOKEN` if you set `hf_repo_id` to upload the result.

**Why is my v5turbo voice worse after many epochs?** Official comments warn that over-training v3/v4/v5
SoVITS (more than about 2–8 epochs) degrades the voice. Keep the official defaults (2 epochs).

**Can I open the Gradio WebUI?** Not in this worker. Use the official GPT-SoVITS app if you want the UI;
this image only runs the training scripts.

**Which GPU?** A 24 GB Ada/Ampere card (RTX 4090, L40S, …) is enough for every version this worker trains.
Blackwell MIG slices are excluded.

## License

MIT for the worker. GPT-SoVITS is MIT, © 2024 RVC-Boss. See [NOTICE](./NOTICE).
