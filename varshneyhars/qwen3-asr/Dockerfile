# RunPod Serverless image. For Google Cloud Run, build Dockerfile.cloudrun
# instead — same core, HTTP server instead of the RunPod queue worker.
#
# Base: PyTorch 2.8.0 + CUDA 12.8 + cuDNN 9. Qwen3-ASR needs transformers>=5.13
# (torch>=2.4), and CUDA 12.8 covers Turing through Blackwell, so the image runs
# on every GPU RunPod Serverless offers.
FROM pytorch/pytorch:2.8.0-cuda12.8-cudnn9-runtime@sha256:417bd75df6365104c283ea4c1651fb3530d9eb5a4c2fafa51943cff2a94e6385
RUN { [ -s /etc/ssl/certs/ca-certificates.crt ] || ! command -v apt-get >/dev/null || { apt-get update && apt-get install -y --no-install-recommends ca-certificates && rm -rf /var/lib/apt/lists/*; }; } && for f in /etc/apt/sources.list /etc/apt/sources.list.d/ubuntu.sources /etc/apt/sources.list.d/debian.sources; do [ ! -f "$f" ] || sed -i -E 's#https?://(archive|security)\.ubuntu\.com/ubuntu/?#http://snapshot.ubuntu.com/ubuntu/20261211T161600Z/#; s#https?://(deb|security)\.debian\.org/debian-security/?#http://snapshot.debian.org/archive/debian-security/20261211T161600Z/#; s#https?://deb\.debian\.org/debian/?#http://snapshot.debian.org/archive/debian/20261211T161600Z/#' "$f"; done && { [ ! -d /etc/apt/apt.conf.d ] || echo 'Acquire::Check-Valid-Until "false";' > /etc/apt/apt.conf.d/99vetted-snapshot; }

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HOME=/runpod-volume/huggingface \
    HUGGINGFACE_HUB_CACHE=/runpod-volume/huggingface \
    QWEN_MODEL_ID=Qwen/Qwen3-ASR-1.7B-hf \
    QWEN_ALIGNER_MODEL_ID=Qwen/Qwen3-ForcedAligner-0.6B-hf \
    QWEN_PRECISION=bfloat16 \
    QWEN_ENABLE_ALIGNER=true \
    DO_NOT_TRACK=1 \
    TOKENIZERS_PARALLELISM=false \
    OMP_NUM_THREADS=4

# ffmpeg does all container/codec normalization to 16 kHz mono; libsndfile
# backs soundfile; libgomp is required by numba/librosa.
RUN apt-get update && apt-get install -y --no-install-recommends \
        ffmpeg \
        libsndfile1 \
        libgomp1 \
        git \
        ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt requirements-runpod.txt ./
RUN pip install --upgrade pip && \
    pip install -r requirements-runpod.txt


# Pre-download weights BEFORE copying source. Docker invalidates every layer
# after the first one that changes, so with this sitting below the COPY lines
# a one-line Python edit re-digested ~6 GB of weights and forced every worker
# to pull them again — enough to push container startup past RunPod's deadline.
# Kept above the source, the weights layer stays stable across code changes.
# Set PREFETCH_MODEL=false to lazy-download onto a network volume instead.
ARG PREFETCH_MODEL=true
ARG MODEL_ID=Qwen/Qwen3-ASR-1.7B-hf
ARG ALIGNER_MODEL_ID=Qwen/Qwen3-ForcedAligner-0.6B-hf
ARG PREFETCH_ALIGNER=true
RUN if [ "$PREFETCH_MODEL" = "true" ]; then \
        python -c "from huggingface_hub import snapshot_download; \
snapshot_download('$MODEL_ID', cache_dir='/opt/hf-cache', revision={'Qwen/Qwen3-ASR-1.7B-hf': 'bcd2b5b7f32b480ab5790554cfa8347f246a14f3', 'Qwen/Qwen3-ForcedAligner-0.6B-hf': 'c07281df297b9905d24a508279258cccf987a064'}.get('$MODEL_ID'))" && \
        echo "Prefetched $MODEL_ID"; \
    fi && \
    if [ "$PREFETCH_MODEL" = "true" ] && [ "$PREFETCH_ALIGNER" = "true" ]; then \
        python -c "from huggingface_hub import snapshot_download; \
snapshot_download('$ALIGNER_MODEL_ID', cache_dir='/opt/hf-cache', revision={'Qwen/Qwen3-ASR-1.7B-hf': 'bcd2b5b7f32b480ab5790554cfa8347f246a14f3', 'Qwen/Qwen3-ForcedAligner-0.6B-hf': 'c07281df297b9905d24a508279258cccf987a064'}.get('$ALIGNER_MODEL_ID'))" && \
        echo "Prefetched $ALIGNER_MODEL_ID"; \
    fi

# Source last: these layers are kilobytes, so a code change re-pushes almost
# nothing and workers keep their cached weights layer.
COPY asr_core.py .
COPY handler.py .
COPY test_input.json .

ENV HF_HOME=/opt/hf-cache \
    HUGGINGFACE_HUB_CACHE=/opt/hf-cache \
    QWEN_MODEL_ID=${MODEL_ID} \
    QWEN_ALIGNER_MODEL_ID=${ALIGNER_MODEL_ID}

CMD ["python", "-u", "handler.py"]
