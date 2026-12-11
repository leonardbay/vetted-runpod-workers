# worker-tokenspeed

[![Runpod](https://api.runpod.io/badge/cannibal3004/worker-tokenspeed)](https://console.runpod.io/hub/cannibal3004/worker-tokenspeed)

Deploy OpenAI-compatible LLM endpoints powered by [TokenSpeed](https://github.com/lightseekorg/tokenspeed) — the speed-of-light inference engine for agentic workloads — as Runpod Serverless workers.

TokenSpeed delivers TensorRT-LLM-level performance with vLLM-level usability, and ships one of the fastest MLA (Multi-head Latent Attention) implementations for NVIDIA Blackwell GPUs. It is built for coding and agentic workloads with 50K+ token contexts. The 0.1.0 release runs on **B200/B300 only** — see [GPU support](#gpu-support).

## Quickstart

1. Deploy from the Runpod Hub (or point a Serverless endpoint at this repo's Docker image).
2. Pick a preset — or set `MODEL_NAME` to any TokenSpeed-supported Hugging Face model.
3. Select GPUs: **NVIDIA B200** (see GPU support below), matching the GPU count to the preset's parallelism.
4. Send requests with the OpenAI SDK or Runpod's native API (below).

### Presets

| Preset | Model | GPUs required | Notes |
|---|---|---|---|
| GPT-OSS 20B | `openai/gpt-oss-20b` | 1× B200 | 131K context |
| GPT-OSS 120B | `openai/gpt-oss-120b` | 4× B200 (set 4 GPUs/worker) | fp8 KV cache, 131K context |
| DeepSeek V4-Flash | `deepseek-ai/DeepSeek-V4-Flash` | 4× B200 | DP + expert parallel, mega_moe backend. **Attach a network volume** for the weights |

> **GPU count:** presets configure the engine flags only. Set the matching **GPUs per worker** count on the endpoint yourself (e.g. 4 for GPT-OSS 120B).

## Usage — OpenAI SDK

The worker exposes TokenSpeed's OpenAI-compatible API through Runpod's `/openai/v1` proxy:

```python
from openai import OpenAI

client = OpenAI(
    api_key="<RUNPOD_API_KEY>",
    base_url="https://api.runpod.ai/v2/<ENDPOINT_ID>/openai/v1",
)

response = client.chat.completions.create(
    model="gpt-oss-20b",  # your SERVED_MODEL_NAME
    messages=[{"role": "user", "content": "Explain KV cache in one paragraph."}],
    max_tokens=256,
)
print(response.choices[0].message.content)
```

Streaming works the same way (`stream=True`). `/v1/chat/completions`, `/v1/completions`, and `/v1/models` are supported.

## Usage — Runpod native API

```bash
curl -X POST "https://api.runpod.ai/v2/<ENDPOINT_ID>/runsync" \
  -H "Authorization: Bearer <RUNPOD_API_KEY>" \
  -H "Content-Type: application/json" \
  -d '{
    "input": {
      "messages": [{"role": "user", "content": "Hello!"}],
      "sampling_params": {"max_tokens": 64, "temperature": 0.7}
    }
  }'
```

| Input shape | Behavior |
|---|---|
| `{"messages": [...], "sampling_params": {...}, "stream": bool}` | Chat completion via `/v1/chat/completions` |
| `{"prompt": "...", "sampling_params": {...}, "stream": bool}` | Text completion via `/v1/completions` |
| `{"openai_route": "/v1/...", "openai_input": {...}}` | OpenAI passthrough (used by the `/openai/v1` proxy) |
| `{"route": "/v1/...", "method": "POST", "body": {...}}` | Generic proxy to any TokenSpeed server route |

With `"stream": true` in the native format, the job streams parsed OpenAI chunk objects; via `/run` you can poll `/stream/<job_id>` for incremental output.

## Environment variables

### Model & serving

| Variable | Default | Maps to |
|---|---|---|
| `MODEL_NAME` (required) | — | positional model argument |
| `SERVED_MODEL_NAME` | `MODEL_NAME` | `--served-model-name` |
| `HF_TOKEN` | — | Hugging Face auth for gated models |
| `REVISION` | — | `--revision` |
| `TRUST_REMOTE_CODE` | `false` | `--trust-remote-code` |
| `LOAD_FORMAT` | `auto` | `--load-format` |
| `CHAT_TEMPLATE` | — | `--chat-template` |
| `TOKENIZER` / `TOKENIZER_MODE` | — | `--tokenizer` / `--tokenizer-mode` |

### Performance & memory

| Variable | Default | Maps to |
|---|---|---|
| `MAX_MODEL_LEN` | model config | `--max-model-len` |
| `GPU_MEMORY_UTILIZATION` | `0.90` | `--gpu-memory-utilization` |
| `MAX_NUM_SEQS` | engine default | `--max-num-seqs` |
| `CHUNKED_PREFILL_SIZE` | `8192` | `--chunked-prefill-size` |
| `MAX_TOTAL_TOKENS` | calculated | `--max-total-tokens` |
| `DTYPE` | `auto` | `--dtype` |
| `QUANTIZATION` | — | `--quantization` (`fp8`, `nvfp4`, `w8a8_fp8`, `compressed-tensors`) |
| `KV_CACHE_DTYPE` | `auto` | `--kv-cache-dtype` (`fp8`, `fp8_e4m3`, …) |
| `ENABLE_PREFIX_CACHING` | engine default | `--[no-]enable-prefix-caching` (`true`/`false`) |
| `ENABLE_KVSTORE` | `false` | KV-store host tier; disabled by default because it pins host RAM at 2× the device KV pool during startup (set `true` to re-enable, tune with `KVSTORE_RATIO`) |
| `ENFORCE_EAGER` | `false` | `--enforce-eager` |

### Parallelism

| Variable | Default | Maps to |
|---|---|---|
| `TENSOR_PARALLEL_SIZE` | `1` | `--tensor-parallel-size` |
| `DATA_PARALLEL_SIZE` | — | `--data-parallel-size` |
| `ENABLE_EXPERT_PARALLEL` | `false` | `--enable-expert-parallel` |
| `EXPERT_PARALLEL_SIZE` | — | `--expert-parallel-size` |

### Backends, parsers & speculative decoding

| Variable | Maps to |
|---|---|
| `ATTENTION_BACKEND` | `--attention-backend` (`mha`, `fa3`, `fa4`, `triton`, `flashinfer`, `trtllm_mla`, `tokenspeed_mla`) |
| `MOE_BACKEND` | `--moe-backend` (e.g. `mega_moe`) |
| `SAMPLING_BACKEND` | `--sampling-backend` |
| `REASONING_PARSER` | `--reasoning-parser` (e.g. `base`, `kimi_k25`) |
| `TOOL_CALL_PARSER` | `--tool-call-parser` |
| `SPECULATIVE_ALGORITHM` | `--speculative-algorithm` (`EAGLE3`, `MTP`, `DFLASH`, `DSPARK`) |
| `SPECULATIVE_DRAFT_MODEL_PATH` | `--speculative-draft-model-path` |
| `SPECULATIVE_NUM_STEPS` | `--speculative-num-steps` |
| `SPECULATIVE_CONFIG` | `--speculative-config` (JSON, overrides the above) |

### Worker behavior

| Variable | Default | Purpose |
|---|---|---|
| `MAX_CONCURRENCY` | `30` | Concurrent requests per worker (the engine batches internally) |
| `SERVER_STARTUP_TIMEOUT` | `1200` | Seconds allowed for engine start incl. model download |
| `RAW_OPENAI_OUTPUT` | `true` | Stream raw SSE on OpenAI routes (keep on for SDK compatibility) |
| `BASE_PATH` | `/runpod-volume` | Weights cache root (falls back to container disk if no volume) |
| `ALLOW_UNSUPPORTED_GPU` | `false` | Skip the fail-fast GPU compute-capability check |
| `TOKENSPEED_EXTRA_ARGS` | — | Escape hatch: extra flags appended verbatim to `tokenspeed serve` |

## Model weights & network volumes

Weights download on first cold start into `BASE_PATH/huggingface-cache`. Without a network volume this lands on the container disk and re-downloads whenever a worker is recycled. For anything beyond small models — and **always** for DeepSeek V4-Flash — attach a [network volume](https://docs.runpod.io/serverless/endpoints/manage-endpoints) so weights persist across workers and cold starts drop dramatically.

## GPU support

**TokenSpeed 0.1.0 runs on NVIDIA B200/B300 only.** The published `tokenspeed-kernel` wheels (and therefore the official `lightseekorg/tokenspeed:0.1.0` release image this worker is built on) contain CUDA kernels compiled exclusively for `sm_100a`/`sm_103a`:

| GPU | Pool | Status |
|---|---|---|
| B200 | `BLACKWELL_180` | ✅ Supported (compute capability 10.0) |
| B300 | — | ✅ Supported (10.3), not yet a Runpod serverless pool |
| H100 / H200 | `ADA_80_PRO` / `HOPPER_141` | ❌ Fails: kernels not compiled for sm_90 (`no kernel image is available`) |
| RTX PRO 6000 Blackwell | `BLACKWELL_96` | ❌ Fails: kernels not compiled for sm_120 |

TokenSpeed's Hopper benchmarks were produced from source builds; if a future release ships Hopper kernels, this worker picks them up by bumping the base image. The worker fails fast with a clear error on unsupported GPUs (`ALLOW_UNSUPPORTED_GPU=true` bypasses the check).

## Development

```
handler.py         Runpod entrypoint: starts the engine, registers the handler
src/config.py      Env var -> `tokenspeed serve` flag mapping
src/engine.py      Engine subprocess lifecycle + /readiness polling
src/routes.py      Native / OpenAI-passthrough / generic-proxy request handling
.runpod/hub.json   Runpod Hub listing metadata
.runpod/tests.json Hub CI tests (Qwen3-0.6B on 1x H100)
```

Build: `docker build -t worker-tokenspeed .` (base image `lightseekorg/tokenspeed:0.1.0`, CUDA 13.0).

## License

MIT. TokenSpeed itself is a project of the [LightSeek Foundation](https://lightseek.org) (MIT).
