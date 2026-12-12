[![Runpod](https://api.runpod.io/badge/runpod-serverless-templates/qwen3.8-27b-q8_0)](https://console.runpod.io/hub/listing/runpod-serverless-templates/qwen3.8-27b-q8_0)

# Qwen3.8-27B Q8_0 on RunPod Serverless

Qwen3.8 27B in Q8_0 quantization (near-lossless quality) with the full 256k-token context window, quantized KV cache, and Flash Attention. Sized for a single 48 GB GPU. Each worker serves one request at a time; RunPod scales workers out under load.

**Drop-in OpenAI API**: the endpoint speaks the OpenAI API directly - point any OpenAI SDK or tool at your endpoint URL and it just works, streaming included. See the snippet below.

Powered by [llama.cpp](https://github.com/ggml-org/llama.cpp). Supported routes:

- `/v1/models`
- `/v1/chat/completions`
- `/v1/completions`

## Using it with an OpenAI SDK

After deploying, point any OpenAI client at your endpoint URL, with your
RunPod API key in place of the OpenAI key:

```python
from openai import OpenAI

client = OpenAI(
    base_url="https://api.runpod.ai/v2/<ENDPOINT_ID>/openai/v1",
    api_key="<YOUR_RUNPOD_API_KEY>",
)

response = client.chat.completions.create(
    model="unsloth/Qwen3.8-27B-GGUF:Q8_0",
    messages=[{"role": "user", "content": "Hello!"}],
    stream=True,
)
for chunk in response:
    print(chunk.choices[0].delta.content or "", end="")
```

`<ENDPOINT_ID>` is shown on your endpoint's page in the RunPod console.

## Configuration

| Setting | Value |
|---|---|
| Model | [`unsloth/Qwen3.8-27B-GGUF`](https://huggingface.co/unsloth/Qwen3.8-27B-GGUF), quantization `Q8_0` (27.1 GB) |
| Context window | 262,144 tokens |
| Recommended VRAM | 48 GB or more |

Everything is pre-configured, but every setting stays adjustable at deploy time - model, quantization, context size, KV cache types, and more. The model is downloaded when a worker cold-starts.

## RunPod queue API

The endpoint also accepts RunPod's job format (`POST /v2/<ENDPOINT_ID>/run`):

```json
{ "input": { "messages": [{ "role": "user", "content": "Hello!" }], "stream": false } }
```

This listing is generated from [eniewold/llama-cpp-runpod](https://github.com/eniewold/llama-cpp-runpod), which also offers a fully configurable any-model template.
