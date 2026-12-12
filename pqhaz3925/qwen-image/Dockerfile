# RunPod Serverless Dockerfile for Qwen-Image
FROM runpod/pytorch:1.0.2-cu1281-torch280-ubuntu2404@sha256:0a360022e8de4375af99430f84e8b38951acc397252163a37ceac7204d01be35
RUN for f in /etc/apt/sources.list /etc/apt/sources.list.d/ubuntu.sources /etc/apt/sources.list.d/debian.sources; do [ ! -f "$f" ] || sed -i -E 's#https?://(archive|security)\.ubuntu\.com/ubuntu/?#http://snapshot.ubuntu.com/ubuntu/20261211T161600Z/#; s#https?://(deb|security)\.debian\.org/debian-security/?#http://snapshot.debian.org/archive/debian-security/20261211T161600Z/#; s#https?://deb\.debian\.org/debian/?#http://snapshot.debian.org/archive/debian/20261211T161600Z/#' "$f"; done && { [ ! -d /etc/apt/apt.conf.d ] || echo 'Acquire::Check-Valid-Until "false";' > /etc/apt/apt.conf.d/99vetted-snapshot; }

# Set working directory
WORKDIR /workspace

# Install system dependencies
RUN apt-get update && apt-get install -y \
    git \
    && rm -rf /var/lib/apt/lists/*

RUN python3 -m pip install --upgrade pip

RUN python3 -m pip install git+https://github.com/huggingface/diffusers@c09288269fc9aa6902686dc29c38ef6af77c8d65
RUN python3 -m pip install transformers accelerate safetensors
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
