# =============================================================================
# Kera2 — Krea 2 Turbo Serverless Worker for RunPod
# Built via RunPod GitHub Integration (30-min build limit, CPU-only)
#
# Model strategy:
#   All models in manyuanrong/kera2-models (HF repo)
#   → RunPod Model Cache auto-downloads to /runpod-volume/huggingface-cache/
#   → start.sh symlinks them into /comfyui/models/ at container start
#   → Image stays ~5GB (no models baked in)
#
# Layer strategy (cache-optimized):
#   L1: System deps + uv     ← rarely changes
#   L2: PyTorch + ComfyUI    ← stable, cached
#   L3: Smoke test            ← stable
#   L4: Handler + app code    ← changes most often (fast rebuild)
# =============================================================================

FROM nvidia/cuda:12.6.3-cudnn-runtime-ubuntu24.04@sha256:8aef630a54bc5c5146ae5ce68e6af5caa3df0fb690bb91544175c91f307e4356
RUN for f in /etc/apt/sources.list /etc/apt/sources.list.d/ubuntu.sources /etc/apt/sources.list.d/debian.sources; do [ ! -f "$f" ] || sed -i -E 's#https?://(archive|security)\.ubuntu\.com/ubuntu/?#http://snapshot.ubuntu.com/ubuntu/20261211T161600Z/#; s#https?://(deb|security)\.debian\.org/debian-security/?#http://snapshot.debian.org/archive/debian-security/20261211T161600Z/#; s#https?://deb\.debian\.org/debian/?#http://snapshot.debian.org/archive/debian/20261211T161600Z/#' "$f"; done && { [ ! -d /etc/apt/apt.conf.d ] || echo 'Acquire::Check-Valid-Until "false";' > /etc/apt/apt.conf.d/99vetted-snapshot; }

ENV DEBIAN_FRONTEND=noninteractive
ENV PIP_PREFER_BINARY=1
ENV PYTHONUNBUFFERED=1
ENV CMAKE_BUILD_PARALLEL_LEVEL=8
ENV PIP_NO_INPUT=1

# ===========================================================================
# Layer 1: System deps + uv (cached — rarely changes)
# ===========================================================================
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3.12 python3.12-venv python3.12-dev \
    git wget curl gcc \
    libgl1 libglib2.0-0 libsm6 libxext6 libxrender1 \
    ffmpeg openssh-server \
    && ln -sf /usr/bin/python3.12 /usr/bin/python \
    && ln -sf /usr/bin/pip3 /usr/bin/pip \
    && apt-get autoremove -y && apt-get clean -y && rm -rf /var/lib/apt/lists/* \
    && wget -qO- https://astral.sh/uv/0.11.28/install.sh | sh \
    && ln -s /root/.local/bin/uv /usr/local/bin/uv \
    && ln -s /root/.local/bin/uvx /usr/local/bin/uvx \
    && uv venv /opt/venv

ENV PATH="/opt/venv/bin:${PATH}"

# ===========================================================================
# Layer 2: PyTorch 2.13.0 (CUDA 13.0) + ComfyUI + deps (cached — stable)
# ===========================================================================
COPY requirements.lock /vetted/requirements.lock
RUN [ -x /opt/venv/bin/python ] || { echo "vetted: /opt/venv/bin/python is not installed at this point; move the vetted lines below the step that installs it" >&2; exit 1; } && \
    if /opt/venv/bin/python -m pip --version >/dev/null 2>&1; then PIP_BREAK_SYSTEM_PACKAGES=1 /opt/venv/bin/python -m pip install --no-cache-dir --no-deps --require-hashes -r /vetted/requirements.lock; \
    else uv pip install --python /opt/venv/bin/python --break-system-packages --no-deps --require-hashes --no-config --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match -r /vetted/requirements.lock; fi && \
    sed -nE 's/^([A-Za-z0-9_.-]+==[^ ;\\]+).*/\1/p' /vetted/requirements.lock > /vetted/constraints.txt
ENV PIP_CONSTRAINT=/vetted/constraints.txt UV_CONSTRAINT=/vetted/constraints.txt
RUN uv pip install pip setuptools wheel \
    && echo "Installing PyTorch 2.13.0 for CUDA 13.0..." \
    && uv pip install torch==2.13.0 torchvision torchaudio \
        --index-url https://download.pytorch.org/whl/cu130 \
    && echo "Cloning ComfyUI v0.27.0..." \
    && git clone --depth 1 --branch v0.27.0 \
        https://github.com/Comfy-Org/ComfyUI.git /comfyui \
    && echo "Installing ComfyUI dependencies..." \
    && uv pip install -r /comfyui/requirements.txt \
    && for r in /comfyui/custom_nodes/*/requirements.txt; do \
         [ -f "$r" ] && uv pip install -r "$r" || true; \
       done \
    && uv pip install "transformers>=4.50.3" "huggingface-hub>=0.26" \
    && echo "ComfyUI + PyTorch installed"

# ===========================================================================
# Layer 3: Build-time smoke test (CPU — verifies import graph)
# ===========================================================================
RUN cd /comfyui && timeout 300 python main.py --quick-test-for-ci --cpu \
    && echo "Smoke test passed"

# ===========================================================================
# Layer 4: Handler deps + application code (changes most often)
# ===========================================================================
RUN uv pip install "runpod~=1.10.0" requests websocket-client

WORKDIR /comfyui
ADD src/extra_model_paths.yaml ./

WORKDIR /
ADD src/start.sh src/network_volume.py handler.py test_input.json ./
ADD .runpod ./.runpod/
RUN chmod +x /start.sh

CMD ["/start.sh"]
