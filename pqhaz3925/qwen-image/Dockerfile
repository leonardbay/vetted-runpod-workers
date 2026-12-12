# RunPod Serverless Dockerfile for Qwen-Image
FROM runpod/pytorch:1.0.2-cu1281-torch280-ubuntu2404@sha256:0a360022e8de4375af99430f84e8b38951acc397252163a37ceac7204d01be35
RUN for f in /etc/apt/sources.list /etc/apt/sources.list.d/ubuntu.sources /etc/apt/sources.list.d/debian.sources; do [ ! -f "$f" ] || sed -i -E 's#https?://(archive|security)\.ubuntu\.com/ubuntu/?#http://snapshot.ubuntu.com/ubuntu/20261211T161600Z/#; s#https?://(deb|security)\.debian\.org/debian-security/?#http://snapshot.debian.org/archive/debian-security/20261211T161600Z/#; s#https?://deb\.debian\.org/debian/?#http://snapshot.debian.org/archive/debian/20261211T161600Z/#' "$f"; done && { [ ! -d /etc/apt/apt.conf.d ] || echo 'Acquire::Check-Valid-Until "false";' > /etc/apt/apt.conf.d/99vetted-snapshot; }

# Set working directory
WORKDIR /workspace
ENV PIP_IGNORE_INSTALLED=1

# Install system dependencies
RUN apt-get update && apt-get install -y \
    git \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.lock /vetted/requirements.lock
RUN [ -x /usr/local/bin/python ] || { echo "vetted: /usr/local/bin/python is not installed at this point; move the vetted lines below the step that installs it" >&2; exit 1; } && \
    if /usr/local/bin/python -m pip --version >/dev/null 2>&1; then PIP_BREAK_SYSTEM_PACKAGES=1 /usr/local/bin/python -m pip install --no-cache-dir --no-deps --require-hashes -r /vetted/requirements.lock; \
    else uv pip install --python /usr/local/bin/python --break-system-packages --no-deps --require-hashes --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match -r /vetted/requirements.lock; fi && \
    sed -nE 's/^([A-Za-z0-9_.-]+==[^ ;\\]+).*/\1/p' /vetted/requirements.lock > /vetted/constraints.txt
ENV PIP_CONSTRAINT=/vetted/constraints.txt UV_CONSTRAINT=/vetted/constraints.txt
RUN python3 -m pip install --upgrade pip

RUN python3 -m pip install git+https://github.com/huggingface/diffusers@c09288269fc9aa6902686dc29c38ef6af77c8d65
RUN python3 -m pip install transformers accelerate safetensors torch==2.8.0
RUN python3 -m pip install hf-transfer

RUN python3 -m pip install pillow

RUN python3 -m pip install runpod

RUN python3 -m pip cache purge

# Copy handler
COPY handler.py /workspace/handler.py

# Point HuggingFace cache to network volume (persistent 100GB storage)
# Model downloads ONCE to volume, then ALL workers share it
ENV HF_HOME=/runpod-volume
ENV TRANSFORMERS_CACHE=/runpod-volume
ENV HF_HUB_CACHE=/runpod-volume

# RunPod will execute this
CMD ["python3", "-u", "handler.py"]
