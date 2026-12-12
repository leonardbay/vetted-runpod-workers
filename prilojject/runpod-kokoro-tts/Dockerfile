# Changed by vetted-runpod-workers: see VETTED.md in this folder for what and why.
# Kokoro-82M TTS worker for Runpod Serverless.
# Model weights + all voices + spaCy English model are baked into the image, so a cold start
# needs no network: it only loads ~330 MB of weights onto the GPU and runs a short warm-up.
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    KOKORO_MODEL_DIR=/models/kokoro \
    HF_HOME=/models/hf \
    HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1 \
    TOKENIZERS_PARALLELISM=false

ARG TORCH_VERSION=2.7.1
ARG TORCH_INDEX=https://download.pytorch.org/whl/cu128
ARG KOKORO_REVISION=f3ff3571791e39611d31c381e3a41a3af07b4987

WORKDIR /app

# CUDA 12.8 build of torch (T4 to Blackwell; driver >= 570).
COPY requirements.lock /vetted/requirements.lock
RUN [ -x /usr/local/bin/python ] || { echo "vetted: /usr/local/bin/python is not installed at this point; move the vetted lines below the step that installs it" >&2; exit 1; } && \
    if /usr/local/bin/python -m pip --version >/dev/null 2>&1; then PIP_BREAK_SYSTEM_PACKAGES=1 /usr/local/bin/python -m pip install --no-cache-dir --no-deps --require-hashes -r /vetted/requirements.lock; \
    else uv pip install --python /usr/local/bin/python --break-system-packages --no-deps --require-hashes --no-config --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match -r /vetted/requirements.lock; fi && \
    sed -nE 's/^([A-Za-z0-9_.-]+==[^ ;\\]+).*/\1/p' /vetted/requirements.lock > /vetted/constraints.txt
ENV PIP_CONSTRAINT=/vetted/constraints.txt UV_CONSTRAINT=/vetted/constraints.txt
RUN pip install "torch==${TORCH_VERSION}" --index-url "${TORCH_INDEX}"

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY download_assets.py .
RUN HF_HUB_OFFLINE=0 KOKORO_REVISION=${KOKORO_REVISION} python download_assets.py

COPY voices.py tts_core.py handler.py server.py start.sh ./

# Build-time smoke test on CPU: loads the baked model and synthesizes one short phrase offline.
RUN KOKORO_DEVICE=cpu KOKORO_LANGS=a python -c "import tts_core as t; e=t.KokoroEngine(); print('build smoke ok', round(e.warmup(),2), 's')"

CMD ["/app/start.sh"]
