# Agent notes — runpod-qwen3-vl-api

## Product

Serverless OpenAI-compatible Qwen3-VL API (OCR / documents / VQA / screenshots) on vLLM. Not a LoRA captioner. Not generic worker-vllm. Do not add Gradio, DashScope, or official web_demo_mm.py.

## Pins

- QwenLM/Qwen3-VL SHA `96588727e44c78b25ba03ea03b8e12f7e64fd0da`
- Default weights `Qwen/Qwen3-VL-4B-Instruct` revision `ebb281ec70b05090aa6165b016eac8ec08e71b17`
- vLLM `0.34.0` (CUDA 13.0 wheels, do not upgrade torch afterwards)
- `qwen-vl-utils==0.0.14`
- Hub release: `targetCommitish=main`, never a SHA

## Defaults

bf16, max_model_len 16384, max_pixels=1280*32*32, min_pixels=256*32*32, refresh_worker=false, weights not baked, cache under `/runpod-volume/qwen3-vl-api/`.

## Do not

- Copy sidecar `.txt` as the primary output
- Enable Qwen2.5-VL-3B or 32B/MoE/Thinking in v1
- Enable both qwen-vl-utils resize and processor resize
- Print secrets or accept tokens in job input

## Published image

- `ghcr.io/prilojject/runpod-qwen3-vl-api:v1.0.0@sha256:cd7f6cf3c7bed248d364f61bb20f87422e563611d3d5ae8da1a43ad90a439752` (same digest as `:smoke-v105`)
- Base: `vllm/vllm-openai:v0.34.0`, torch 2.14.0+cu130, CUDA 13.0. Official image `TORCH_CUDA_ARCH_LIST` includes `12.0` (sm_120). Do not exclude Blackwell GPUs for missing kernels. Keep excluding undersized PRO 6000 MIG `1g.24gb` / `2g.48gb` slices for memory.
- Hub listing Dockerfile is the thin `.runpod/Dockerfile` pin. Do not commit `Dockerfile.smoke`.
