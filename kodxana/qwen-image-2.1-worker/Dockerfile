# syntax=docker/dockerfile:1
# Changed by vetted-runpod-workers: see VETTED.md in this folder for what and why.
ARG BASE_IMAGE=pytorch/pytorch:2.8.0-cuda12.8-cudnn9-runtime@sha256:417bd75df6365104c283ea4c1651fb3530d9eb5a4c2fafa51943cff2a94e6385
FROM ${BASE_IMAGE}
RUN for f in /etc/apt/sources.list /etc/apt/sources.list.d/ubuntu.sources; do [ ! -f "$f" ] || sed -i -E 's#https?://(archive|security)\.ubuntu\.com/ubuntu/?#http://snapshot.ubuntu.com/ubuntu/20261209T133400Z/#' "$f"; done

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HUB_DISABLE_TELEMETRY=1 \
    HF_HOME=/opt/huggingface \
    TOKENIZERS_PARALLELISM=false
WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt /app/requirements.txt
COPY requirements.lock /vetted/requirements.lock
RUN [ -x /opt/conda/bin/python ] || { echo "vetted: /opt/conda/bin/python is not installed at this point; move the vetted lines below the step that installs it" >&2; exit 1; } && \
    if /opt/conda/bin/python -m pip --version >/dev/null 2>&1; then PIP_BREAK_SYSTEM_PACKAGES=1 /opt/conda/bin/python -m pip install --no-cache-dir --no-deps --require-hashes -r /vetted/requirements.lock; \
    else uv pip install --python /opt/conda/bin/python --break-system-packages --no-deps --require-hashes -r /vetted/requirements.lock; fi && \
    sed -nE 's/^([A-Za-z0-9_.-]+==[^ ;\\]+).*/\1/p' /vetted/requirements.lock > /vetted/constraints.txt
ENV PIP_CONSTRAINT=/vetted/constraints.txt UV_CONSTRAINT=/vetted/constraints.txt
RUN python -m pip install --no-cache-dir -r /app/requirements.txt \
    && python -m pip check

COPY scripts/check_runtime.py /app/scripts/check_runtime.py
RUN python /app/scripts/check_runtime.py
COPY qwen_worker /app/qwen_worker
COPY scripts/download_model.py /app/scripts/download_model.py

# Download the pinned checkpoint into an image layer; no GPU is needed to build.
# Keep this outside /runpod-volume so a mounted volume cannot hide the weights.
RUN python /app/scripts/download_model.py

# Runtime resolves the baked snapshot locally and never checks Hugging Face.
ENV HF_HUB_OFFLINE=1

COPY handler.py /app/handler.py
COPY examples /app/examples
CMD ["python", "-u", "/app/handler.py"]
