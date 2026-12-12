# TabbyAPI EXL3 for Runpod

[![Runpod](https://img.shields.io/badge/Runpod-Hub-7c3aed)](https://console.runpod.io/hub/listing/prilojject/runpod-tabbyapi)
[![License: AGPL-3.0](https://img.shields.io/badge/License-AGPL--3.0-blue.svg)](LICENSE)

Headless [TabbyAPI](https://github.com/theroyallab/tabbyAPI) (the official ExLlamaV3 API server) packaged as a Runpod Serverless worker. It serves a fast **OpenAI-compatible** API for large language models in **EXL3** quants (and native FP16/BF16).

This is **not** a vLLM “run any Hugging Face model” worker, **not** GGUF / llama.cpp, and **not** TensorRT-LLM. There is **no Gradio** and the official TabbyAPI web UI is **not** started. Inside the container TabbyAPI binds **127.0.0.1:5000** only; the Runpod handler proxies `/v1/chat/completions` and `/v1/completions`.

TabbyAPI is a rolling-release hobby project and “is not meant to run on production servers.” This listing does not promise a production SLA.

## What you send / what you get

**Send** a job input in OpenAI style:

- Chat: `messages` (list of `{role, content}`)
- Completion: `prompt`
- Optional: `model_id`, `revision`, `max_tokens`, `temperature`, `top_p`, `top_k`, `max_seq_len`, `cache_size`, `stop`, `seed`, `stream` (default `false`)

**Get** an OpenAI-compatible JSON body (`id`, `choices`, `usage`) plus worker metadata: `status`, `worker_version`, `gpu`, `config` (model, revision, `max_seq_len`, `cache_size` — no secrets), `elapsed_seconds`, `warnings`.

Do **not** put API keys, `HF_TOKEN`, or other secrets in the job input. If a gated model needs a token, set `HF_TOKEN` as a Runpod secret. The default model is public and does not need one.

The loaded model stays in worker memory (`refresh_worker: false`).

## Defaults

| | Default |
| --- | --- |
| Server | TabbyAPI at pin `47281587fafbd69e50aaf77c7626f390811126b6` (14 Nov 2026), ExLlamaV3 **1.6.7**, torch **2.9.0+cu128**, Python 3.12 |
| Model | [`turboderp/Qwen3-8B-exl3`](https://huggingface.co/turboderp/Qwen3-8B-exl3), revision **`4.0bpw`** (`1fd66d10f8fbdf071a0ff35842a2d1bf0df94b45`) |
| Format | EXL3 4.0 bpw, **~4.849 GiB**, Apache-2.0, `gated: false` |
| Context (smoke / default) | `max_seq_len=4096`, `cache_size=4096` (must be set; cache is a multiple of 256) |
| GPU | Comfortable on an RTX 4090 24 GB |
| Weights | **Not** baked into the image. Cached under `/runpod-volume/tabbyapi/models` when a volume is attached |

Always pass `max_seq_len` and `cache_size`. Some model cards advertise a huge default context; if those values are left unset, TabbyAPI can try to allocate a KV cache far larger than VRAM and OOM even a small model ([TabbyAPI #497](https://github.com/theroyallab/tabbyAPI/issues/497)).

Do **not** download revision `main` of turboderp EXL3 repos — that branch is often almost empty. Use the bpw branch or the pinned SHA.

## Example job

```json
{
  "input": {
    "model_id": "turboderp/Qwen3-8B-exl3",
    "revision": "1fd66d10f8fbdf071a0ff35842a2d1bf0df94b45",
    "messages": [
      {"role": "user", "content": "Reply with the single word pong."}
    ],
    "max_tokens": 16,
    "temperature": 0,
    "max_seq_len": 4096,
    "cache_size": 4096
  }
}
```

A completion-style body (`prompt` instead of `messages`) is also accepted. Chat templates come from the model / TabbyAPI — this worker does not invent its own.

Set `stream: true` if you want TabbyAPI to stream internally; the job still returns **one** complete OpenAI-style object so the Serverless job does not hang on an SSE connection.

## Recommended models (optional, not the Hub smoke test)

All of the following from [turboderp](https://huggingface.co/turboderp) are `gated: false`. Their `main` branch is often empty — always pin a bpw branch or SHA.

- **24 GB (4090):** the default 8B 4.0bpw. Optional: `turboderp/Qwen3.5-9B-exl3` at `4.00bpw` (`01192d8c6d9cbd94f9cf99c0ddb85e9e217ccc01`, ~6.71 GiB, Apache-2.0). A 27B at 2.00–3.00bpw can fit but is not the default.
- **48 GB:** `turboderp/Qwen3.8-27B-exl3` at `4.00bpw` (`113cf7ab958054860e43fb7f3063b1af19171095`, ~15.73 GiB, Apache-2.0). 5.00 / 6.00bpw (~18–21 GiB) if you want a higher bitrate and longer context.
- **80 GB:** the same 27B at **6.00bpw** (~21 GiB) with a longer context, or `turboderp/Llama-3.1-70B-Instruct-exl3` at 4.0bpw (`25a8e5aa89d15d5882a196528a0673c9c160ead7`, ~34.59 GiB) / 5.0bpw (~42.56 GiB). The 70B option uses the **Llama 3.1 Community License**, not Apache-2.0, and is **not** the default.

`turboderp/Qwen3.8-Flash-Next-exl3` is not recommended in v1 (card license `other` / `qwen-community-1.0`, 4.05bpw ≈ 100 GiB).

Change the model through env (`MODEL_ID`, `MODEL_REVISION`) or the job input (`model_id`, `revision`). EXL2 is not supported on this build (TabbyAPI `main` keeps EXL3 and FP16/BF16 only).

## EXL3 vs vLLM / GGUF

| | This worker | Typical vLLM worker | llama.cpp / GGUF |
| --- | --- | --- | --- |
| Format | EXL3 (and native FP16/BF16) | HF / AWQ / GPTQ / FP8, … | GGUF |
| Backend | TabbyAPI + ExLlamaV3 | vLLM | llama.cpp |
| Best at | High-quality low-bit EXL3 on a single NVIDIA GPU | Broad model coverage, continuous batching | CPU / Apple / mixed GGUF zoo |
| Not for | GGUF, EXL2, TensorRT-LLM | EXL3-specific quants | EXL3 |

## FAQ

**Why is the context fixed at 4096 for the smoke test?**
To keep VRAM predictable. You can raise `max_seq_len` and `cache_size` together (cache must be a multiple of 256) if the GPU has room. 8192 is a reasonable working default on 24 GB with the 8B 4.0bpw model.

**Can I open the TabbyAPI UI or port 5000?**
No. The server is loopback-only. Use the Runpod job interface or an OpenAI-compatible client against your endpoint.

**Why is `enable_thinking` off by default?**
Qwen3 (including the default 8B EXL3) can spend its whole `max_tokens` budget on `reasoning_content` and leave `message.content` empty. This worker defaults to `enable_thinking: false` so a short OpenAI-style chat returns the answer in `content`. Set `enable_thinking: true` (or `chat_template_kwargs`) if you want the thinking trace.

**Why does `usage` show timings instead of token counts?**
TabbyAPI on this pin returns `usage` as `prompt_time` / `completion_time` / `total_time` (and a `timings` object), not OpenAI's `prompt_tokens` / `completion_tokens` / `total_tokens`. This worker forwards that body as-is.

**Do I need an Hugging Face token?**
Not for the default 8B 4.0bpw weights. Use a Runpod secret named `HF_TOKEN` only for gated models. Never put tokens in the job payload.

**Will the image grow when you “pull latest TabbyAPI”?**
No. TabbyAPI is a rolling release with no tags; this image pins commit `47281587fafbd69e50aaf77c7626f390811126b6` and ExLlamaV3 1.6.7. It does not follow `ghcr.io/theroyallab/tabbyapi:latest`.

**Why AGPL-3.0 instead of MIT?**
TabbyAPI is AGPL-3.0. This repository and the image include and serve that code over a network, so they are AGPL-3.0 as well. Source stays public.

## License

- **Worker and image: [AGPL-3.0](LICENSE).** Includes [TabbyAPI](https://github.com/theroyallab/tabbyAPI) (AGPL-3.0) by kingbri, Splice86, and Turboderp.
- **ExLlamaV3:** MIT, © 2025 Turboderp.
- **Default weights** `turboderp/Qwen3-8B-exl3` (4.0bpw): Apache-2.0. Base model [Qwen/Qwen3-8B](https://huggingface.co/Qwen/Qwen3-8B) by Qwen / Alibaba Cloud; quantized by turboderp.

See [NOTICE](NOTICE) for the full attribution. Optional 70B Llama quants are under the Llama 3.1 Community License and are not the default.
