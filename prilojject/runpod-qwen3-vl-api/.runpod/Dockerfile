# Runpod Hub always builds from a Dockerfile. This thin file lets the Hub
# reuse the already-built public image instead of compiling the worker again.
# The real build recipe lives in the repository-root Dockerfile.
#
# Pin the digest (not a floating :latest). Releases of this repo must still
# use targetCommitish=main — this digest is the image pin, not the git target.
#
# Base: the Coder 2 RTX 4090 smoke image (Dockerfile.smoke, not committed),
# which starts from vllm/vllm-openai:v0.34.0 + qwen-vl-utils 0.0.14.
# Manifest digest sha256:cd7f6cf3c7bed248d364f61bb20f87422e563611d3d5ae8da1a43ad90a439752
# (also tagged :smoke-v105). torch 2.14.0+cu130, CUDA 13.0.
# Official image ENV TORCH_CUDA_ARCH_LIST includes 12.0, and the cu130 torch
# wheel ships sm_120, so this listing is not arch-blocked on Blackwell.
# Undersized RTX PRO 6000 Blackwell Server Edition MIG slices stay excluded
# in hub.json for memory, not for architecture.
FROM ghcr.io/prilojject/runpod-qwen3-vl-api:v1.0.0@sha256:cd7f6cf3c7bed248d364f61bb20f87422e563611d3d5ae8da1a43ad90a439752
COPY src/inference.py /app/src/inference.py
