# syntax=docker/dockerfile:1
FROM runpod/pytorch:2.2.0-py3.10-cuda12.1.1-devel-ubuntu22.04@sha256:75bf115d87ee3813f8026fed3e11bae3bf68bfd789a9566878735245b723ef8b
RUN { [ -s /etc/ssl/certs/ca-certificates.crt ] || ! command -v apt-get >/dev/null || { apt-get update && apt-get install -y --no-install-recommends ca-certificates && rm -rf /var/lib/apt/lists/*; }; } && for f in /etc/apt/sources.list /etc/apt/sources.list.d/ubuntu.sources /etc/apt/sources.list.d/debian.sources; do [ ! -f "$f" ] || sed -i -E 's#https?://(archive|security)\.ubuntu\.com/ubuntu/?#http://snapshot.ubuntu.com/ubuntu/20261211T161600Z/#; s#https?://(deb|security)\.debian\.org/debian-security/?#http://snapshot.debian.org/archive/debian-security/20261211T161600Z/#; s#https?://deb\.debian\.org/debian/?#http://snapshot.debian.org/archive/debian/20261211T161600Z/#' "$f"; done && { [ ! -d /etc/apt/apt.conf.d ] || echo 'Acquire::Check-Valid-Until "false";' > /etc/apt/apt.conf.d/99vetted-snapshot; }

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TOKENIZERS_PARALLELISM=false

WORKDIR /workspace

# System deps for Pillow, CairoSVG (cairo + pango + fonts)
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender1 \
    libcairo2 \
    libcairo2-dev \
    libpango-1.0-0 \
    libpangocairo-1.0-0 \
    libfontconfig1 \
    fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

# Copy source
COPY . /workspace

# Upgrade pip
RUN pip install --no-cache-dir --upgrade pip

# Install PyTorch with CUDA 12.1 wheels (compatible with Runpod 12.x)
# This index serves cu121 wheels; CPU fallback isn't needed on GPU runtimes.

# Core Python deps
RUN pip install --no-cache-dir -r requirements.txt

# Default ENV (can be overridden by Runpod env settings)
ENV WEIGHT_PATH=/runpod-volume/OmniSVG \
    WEIGHT_PATH_4B=/runpod-volume/OmniSVG1.1_4B \
    WEIGHT_PATH_8B=/runpod-volume/OmniSVG1.1_8B \
    CONFIG_PATH=/workspace/config.yaml \
    QWEN_LOCAL_DIR=/runpod-volume/Qwen2.5-VL-3B-Instruct \
    QWEN_MODEL_4B=/runpod-volume/Qwen2.5-VL-3B-Instruct \
    QWEN_MODEL_8B=/runpod-volume/Qwen2.5-VL-7B-Instruct \
    SVG_TOKENIZER_CONFIG=/workspace/config.yaml \
    ENABLE_DUMMY=true

# Serverless entrypoint
CMD ["python", "-u", "handler.py"]
