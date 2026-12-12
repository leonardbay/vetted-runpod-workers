# ---------------------------------------------------------------------------
# 🧠 Chatterbox Multilingual TTS — RunPod Serverless Optimized Dockerfile
# ---------------------------------------------------------------------------
# • CUDA 12.4 + PyTorch 2.6 base
# • Builds quickly and caches pip layers efficiently
# • Includes multilingual Chatterbox model
# • Handler-based entrypoint for RunPod Serverless
# ---------------------------------------------------------------------------

FROM pytorch/pytorch:2.6.0-cuda12.4-cudnn9-runtime@sha256:77f17f843507062875ce8be2a6f76aa6aa3df7f9ef1e31d9d7432f4b0f563dee
RUN for f in /etc/apt/sources.list /etc/apt/sources.list.d/ubuntu.sources /etc/apt/sources.list.d/debian.sources; do [ ! -f "$f" ] || sed -i -E 's#https?://(archive|security)\.ubuntu\.com/ubuntu/?#http://snapshot.ubuntu.com/ubuntu/20261211T161600Z/#; s#https?://(deb|security)\.debian\.org/debian-security/?#http://snapshot.debian.org/archive/debian-security/20261211T161600Z/#; s#https?://deb\.debian\.org/debian/?#http://snapshot.debian.org/archive/debian/20261211T161600Z/#' "$f"; done && { [ ! -d /etc/apt/apt.conf.d ] || echo 'Acquire::Check-Valid-Until "false";' > /etc/apt/apt.conf.d/99vetted-snapshot; }

# --- System dependencies ---
RUN apt-get update && apt-get install -y --no-install-recommends \
    git ffmpeg libsndfile1 build-essential python3-venv && \
    rm -rf /var/lib/apt/lists/*

# --- Working directory ---
WORKDIR /workspace

# --- Copy dependency lists first (for layer caching) ---
COPY requirements.txt .

# --- Create venv and install deps in correct order ---
RUN python3 -m venv /workspace/venv && \
    . /workspace/venv/bin/activate && \
    pip install --upgrade pip setuptools wheel && \
    # Preinstall core libs that pkuseg needs
    pip install numpy==1.26.4 cython && \
    # Install pkuseg first with isolation disabled
    pip install pkuseg==0.0.25 --no-build-isolation && \
    # Then the rest (split for cache efficiency)
    pip install -r requirements.txt && \
    # Optional: clean pip cache to save space
    rm -rf ~/.cache/pip
COPY requirements.lock /vetted/requirements.lock
RUN [ -x /workspace/venv/bin/python ] || { echo "vetted: /workspace/venv/bin/python is not installed at this point; move the vetted lines below the step that installs it" >&2; exit 1; } && \
    if /workspace/venv/bin/python -m pip --version >/dev/null 2>&1; then PIP_BREAK_SYSTEM_PACKAGES=1 /workspace/venv/bin/python -m pip install --no-cache-dir --no-deps --require-hashes --force-reinstall --no-build-isolation -r /vetted/requirements.lock; \
    else uv pip install --python /workspace/venv/bin/python --break-system-packages --no-deps --require-hashes --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match --force-reinstall -r /vetted/requirements.lock; fi && \
    sed -nE 's/^([A-Za-z0-9_.-]+==[^ ;\\]+).*/\1/p' /vetted/requirements.lock > /vetted/constraints.txt
ENV PIP_CONSTRAINT=/vetted/constraints.txt UV_CONSTRAINT=/vetted/constraints.txt
RUN /workspace/venv/bin/pip install --no-cache-dir torch==2.7.1+cu128 torchaudio==2.7.1+cu128 torchvision==0.22.1+cu128 \
    --index-url https://download.pytorch.org/whl/cu128

# --- Copy rest of project ---
COPY . .

# --- Ensure multilingual config exists ---
RUN echo -e "\nmodel:\n  repo_id: ResembleAI/chatterbox-multilingual" > /workspace/config.yaml

# --- Entrypoint for RunPod Serverless ---
CMD ["/workspace/venv/bin/python", "handler.py"]
