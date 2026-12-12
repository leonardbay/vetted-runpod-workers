# syntax=docker/dockerfile:1
# Changed by vetted-runpod-workers: see VETTED.md in this folder for what and why.

# FLUX.2 klein worker for Runpod Serverless.
#
# Two build arguments matter:
#
#   BAKE_VARIANT   which profile's weights go into the image (default klein-4b)
#   BAKE_WEIGHTS   set to 0 to build a weightless image; it then downloads on
#                  first boot. CI uses this so a pull request does not pull
#                  12 GB of checkpoints just to prove the image builds.
#
# Everything else — ComfyUI's revision, the CUDA base, the torch build — is
# pinned, because "whatever was latest when this layer was rebuilt" is not a
# reproducible deployment.

FROM nvidia/cuda:12.8.1-cudnn-runtime-ubuntu24.04@sha256:ac55d124da4882b497f732d8dfd9a702d5447a5f29d08d56da6f64f0a1eb34bc
RUN for f in /etc/apt/sources.list /etc/apt/sources.list.d/ubuntu.sources /etc/apt/sources.list.d/debian.sources; do [ ! -f "$f" ] || sed -i -E 's#https?://(archive|security)\.ubuntu\.com/ubuntu/?#http://snapshot.ubuntu.com/ubuntu/20261211T161600Z/#; s#https?://(deb|security)\.debian\.org/debian-security/?#http://snapshot.debian.org/archive/debian-security/20261211T161600Z/#; s#https?://deb\.debian\.org/debian/?#http://snapshot.debian.org/archive/debian/20261211T161600Z/#' "$f"; done && { [ ! -d /etc/apt/apt.conf.d ] || echo 'Acquire::Check-Valid-Until "false";' > /etc/apt/apt.conf.d/99vetted-snapshot; }

ARG COMFYUI_REF=v0.34.0
ARG BAKE_VARIANT=klein-4b
ARG BAKE_TEXT_ENCODER=bf16
ARG BAKE_WEIGHTS=1

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_BREAK_SYSTEM_PACKAGES=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HOME=/root/.cache/huggingface \
    HF_HUB_ENABLE_HF_TRANSFER=0 \
    PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True

RUN apt-get update && apt-get install -y --no-install-recommends \
        python3 \
        python3-pip \
        git \
        ca-certificates \
        libgl1 \
        libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/* \
    && ln -sf /usr/bin/python3 /usr/local/bin/python

# torch first, from the CUDA 12.8 index. Installing it before ComfyUI's
# requirements stops the unpinned `torch` line there from resolving to a
# different build.
COPY requirements.lock /vetted/requirements.lock
RUN [ -x /usr/local/bin/python ] || { echo "vetted: /usr/local/bin/python is not installed at this point; move the vetted lines below the step that installs it" >&2; exit 1; } && \
    if /usr/local/bin/python -m pip --version >/dev/null 2>&1; then PIP_BREAK_SYSTEM_PACKAGES=1 /usr/local/bin/python -m pip install --no-cache-dir --no-deps --require-hashes -r /vetted/requirements.lock; \
    else uv pip install --python /usr/local/bin/python --break-system-packages --no-deps --require-hashes --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match -r /vetted/requirements.lock; fi && \
    sed -nE 's/^([A-Za-z0-9_.-]+==[^ ;\\]+).*/\1/p' /vetted/requirements.lock > /vetted/constraints.txt
ENV PIP_CONSTRAINT=/vetted/constraints.txt UV_CONSTRAINT=/vetted/constraints.txt
RUN pip install --index-url https://download.pytorch.org/whl/cu128 \
        torch==2.11.0 \
        torchvision==0.26.0 \
        torchaudio==2.11.0

# ComfyUI, pinned. The tag is resolved to a commit so the layer is stable even
# if the tag is ever moved.
RUN git clone --depth 1 --branch ${COMFYUI_REF} \
        https://github.com/comfyanonymous/ComfyUI.git /comfyui \
    && cd /comfyui \
    && git rev-parse HEAD > /comfyui/.commit \
    && rm -rf /comfyui/.git
RUN env -u PIP_CONSTRAINT pip install -r /comfyui/requirements.txt

WORKDIR /worker
COPY requirements.txt /worker/requirements.txt
RUN pip install -r /worker/requirements.txt

COPY app /worker/app
COPY bootstrap /worker/bootstrap
COPY scripts /worker/scripts
COPY handler.py /worker/handler.py

# Weights. A layer of its own so changing the worker's Python does not force a
# re-download of several gigabytes.
RUN if [ "${BAKE_WEIGHTS}" = "1" ]; then \
        python3 /worker/scripts/fetch_weights.py "${BAKE_VARIANT}" \
            --text-encoder "${BAKE_TEXT_ENCODER}" ; \
    else \
        echo "skipping weight bake; the worker will download on first boot" ; \
    fi \
    && rm -rf /root/.cache/huggingface /tmp/hf-cache

ENV PYTHONPATH=/worker \
    FLUX2_BAKED_VARIANT=${BAKE_VARIANT}

CMD ["python3", "-u", "/worker/handler.py"]
