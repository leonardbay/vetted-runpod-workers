# Agent notes — runpod-tabbyapi

## What this worker is

A Runpod Serverless **headless OpenAI-compatible API** for large language models in **EXL3** quants (and native FP16/BF16). Inside the container, official TabbyAPI (ExLlamaV3) binds **127.0.0.1:5000** only. The handler proxies `/v1/chat/completions` and `/v1/completions`.

Do **not** start Gradio or the official TabbyAPI web UI. Do **not** publish port 5000. Do **not** add vLLM, GGUF/llama.cpp, ExLlamaV2, EXL2, or TensorRT-LLM. Do **not** bake weights into the image. Do **not** use the floating `ghcr.io/theroyallab/tabbyapi:latest` as a pin.

## Pinned upstream

- TabbyAPI (`theroyallab/tabbyAPI`) has no tags. Pin SHA `47281587fafbd69e50aaf77c7626f390811126b6` (written to `/opt/tabbyapi.commit`). Extra `cu12` on this SHA installs ExLlamaV3 **1.6.7** and torch **2.9.0+cu128**. Python 3.12. Do not install `.[extras]` (infinity-emb).
- Default weights: `turboderp/Qwen3-8B-exl3` @ `1fd66d10f8fbdf071a0ff35842a2d1bf0df94b45` (branch `4.0bpw`, ~4.849 GiB, public, Apache-2.0, no token). Cache under `/runpod-volume/tabbyapi/models/`. The `main` branch of turboderp EXL3 repos is often almost empty — never download it.
- The SHA is the upstream pin only. GitHub releases of *this* repo must use `targetCommitish=main` (a SHA target breaks Runpod Hub's `git clone -b`).

## Defaults to keep

- 8B EXL3 4.0bpw, default GPU 24 GB (RTX 4090)
- `max_seq_len=4096`, `cache_size=4096` (always set; cache is a multiple of 256). A huge model-card context can OOM the worker (TabbyAPI #497).
- `enable_thinking=false` by default. If it is true, Qwen3 can spend a short `max_tokens` budget on `reasoning_content` and leave `message.content` empty.
- `refresh_worker=false` (keep the model in memory)
- `containerDiskInGb=80`, `log_auth_keys=false`, host `127.0.0.1`
- TabbyAPI on this pin returns `usage` as timings (`prompt_time`, `completion_time`, `total_time`), not OpenAI `prompt_tokens` / `completion_tokens`. Forward that body; do not invent token counts.
- 27B / 70B are options only; do not smoke them and do not make them the default. 70B uses the Llama 3.1 Community License.

## License (strict)

- Worker and image: **AGPL-3.0**, same as TabbyAPI. Do **not** describe this repository or the image as MIT. Keep LICENSE and NOTICE, and keep the source public.
- ExLlamaV3: MIT, © 2025 Turboderp.
- Default weights: Apache-2.0 (Qwen / Alibaba Cloud; quantized by turboderp). Attribute all three in README and NOTICE.

## Tests

- Unit tests (`tests/`) must run without a GPU and without model weights.
- The Hub smoke test is one case only: `tabbyapi_qwen3_8b_exl3_smoke` — default 8B 4.0bpw, “Reply with the single word pong.”, max_tokens 16, temperature 0, 4096 context, RTX 4090, timeout 15 min.
- After a paid GPU test: delete the endpoint, pod and registry auth. Confirm with GraphQL that leftover smoke endpoints are gone. Leave protected pods `92anyumh6q7jrf` and `oejzh2afh8hcym` (and volumes `13faqbphuo`, `fv2c638zex`) untouched. A template delete may stay locked ~90 minutes — use a background retry; do not wait in the foreground.

## Secrets

Never print `RUNPOD_API_KEY`, `HF_TOKEN`, `gh` tokens, or `BUCKET_*` values. Never accept tokens in the job input. If a gated optional model needs a token, use a Runpod secret named `HF_TOKEN`.
