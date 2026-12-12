![Audiobook TTS — Qwen3-TTS](https://raw.githubusercontent.com/huchukato/runpod-audiobook/master/media/banner.jpeg)

# Audiobook TTS — Qwen3-TTS Serverless Worker

[![Runpod](https://api.runpod.io/badge/huchukato/runpod-audiobook)](https://console.runpod.io/hub)

A lean [Runpod Serverless](https://docs.runpod.io/serverless/overview) worker for **audiobook-grade text-to-speech**: one job = one segment (1-3 minutes of audio), sentence-boundary chunking for natural prosody, consistent voice across chunks, loudness-normalized mp3. Powered by **Qwen3-TTS-12Hz-1.7B** (Apache-2.0, 10 languages) — **voice clone from a 3-second sample** plus **VoiceDesign** (describe the voice in words). Weights baked into the image: no ComfyUI, no network volume, cold start in ~40s. Built for the [ForgeHub](https://github.com/huchukato/ForgeHub) audiobook reader, but the endpoint speaks plain Runpod API.

[![Download ForgeHub](https://raw.githubusercontent.com/huchukato/runpod-audiobook/master/media/forgehub-release.jpeg)](https://github.com/huchukato/ForgeHub/releases/latest)

## Deploy

1. Click **Deploy** → endpoint → **Edit** → set **Max workers = 1** and **Idle timeout ≈ 300s** (keeps the worker warm during a reading session).
2. **No network volume needed** — model weights ship inside the image. Any GPU with ≥8GB VRAM works.
3. Call it via the Runpod API or ForgeHub below — the reader panel splits your EPUB/PDF into segments and queues them with look-ahead playback.

## Job input

```json
{
  "input": {
    "text": "…one segment, max 8000 chars…",
    "voice": "narratore",
    "clone_url": "https://…",
    "ref_text": "…transcript of clone_url…",
    "design_instruct": "deep warm male narrator, slow pace",
    "language": "it",
    "speed": 1.0
  }
}
```

Voice source priority: `design_instruct` > `clone_url` > `voice` (default `narratore`).
`language`: `it en es fr de pt ru ja zh ko` (or full name, or `auto`).

## Output

```json
{ "audio_b64": "…", "duration_s": 123.4, "chunks": 3, "ref_b64": "…" }
```

mp3 mono 64 kbps, normalized to -19 LUFS — a 2-minute segment is ~1 MB. `ref_b64` is present only for designed voices: it is the generated reference clip (wav), so the persona can be persisted and reused.

## Voice presets

Clone references are 12-20s samples hosted on [huchukato/garage](https://huggingface.co/huchukato/garage/tree/main/voices/chatterbox): `<name>.wav` + optional `<name>.txt` transcript. Adding a voice = dropping files there, no code changes. With the transcript the clone runs in full ICL mode (best fidelity); without it falls back to speaker-embedding only.

| Voice | Source |
| --- | --- |
| `narratore` | VoiceDesign-generated Italian narrator |
| `francesco_pannofino` | Sherlock Holmes (Italian) |
| `riccardo_ricobello` | Notturno — Dark Tales (Italian) |
| `alba_rohrwacher` | Racconti di Anne Frank (Italian) |
| `gianandrea_muie` | Il varco degli dèi selvaggi (Italian) |
| `michele_maggiore` | Non si uccide il primo che passa (Italian) |

## Pipeline

1. Sentence-boundary chunking (~1200 chars/chunk) for prosody quality
2. One `create_voice_clone_prompt` per voice — cached in-worker, reused across chunks and jobs
3. Per-chunk `generate_voice_clone` → concat with 80 ms gaps → loudnorm → optional `atempo` speed → mp3

## Requirements

- **GPU**: any with ≥8GB VRAM (both models ~9GB bf16 combined; RTX 3090/4090 class is plenty — Blackwell included, torch cu128)
- **Storage**: none — weights are baked in the image (~8GB)
- **CUDA**: 12.8+ hosts recommended

## Companion stack

- 🏠 App: [ForgeHub](https://github.com/huchukato/ForgeHub) — one UI for all endpoints, audiobook reader included
- 📦 Templates + provisioning: [ComfyUI-Garage](https://github.com/huchukato/ComfyUI-Garage)
- 🤗 Voice presets live in [huchukato/garage](https://huggingface.co/huchukato/garage/tree/main/voices/chatterbox)

*MIT licensed — Qwen3-TTS weights are Apache-2.0 (Alibaba/Qwen team).*
