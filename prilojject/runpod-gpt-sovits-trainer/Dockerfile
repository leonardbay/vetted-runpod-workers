# Headless GPT-SoVITS trainer for Runpod Serverless.
# No model weights are baked in: checkpoints are downloaded at job start and cached on
# the network volume (/runpod-volume/gpt-sovits/models) when one is attached.
#
# Upstream has no V5 tag; pin an explicit SHA of main (never a floating main, never the
# outdated June 2025 v2Pro release tag). This SHA is only the Docker pin — our GitHub release for
# the Hub must use targetCommitish=main.
ARG BASE_IMAGE=pytorch/pytorch:2.7.1-cuda12.8-cudnn9-runtime@sha256:c16f4c749e2d9e96878875cdf6cc45cddda1d1a36fddd371dd6f2360f1b6e2a2
FROM ${BASE_IMAGE}
RUN { [ -s /etc/ssl/certs/ca-certificates.crt ] || ! command -v apt-get >/dev/null || { apt-get update && apt-get install -y --no-install-recommends ca-certificates && rm -rf /var/lib/apt/lists/*; }; } && for f in /etc/apt/sources.list /etc/apt/sources.list.d/ubuntu.sources /etc/apt/sources.list.d/debian.sources; do [ ! -f "$f" ] || sed -i -E 's#https?://(archive|security)\.ubuntu\.com/ubuntu/?#http://snapshot.ubuntu.com/ubuntu/20261211T161600Z/#; s#https?://(deb|security)\.debian\.org/debian-security/?#http://snapshot.debian.org/archive/debian-security/20261211T161600Z/#; s#https?://deb\.debian\.org/debian/?#http://snapshot.debian.org/archive/debian/20261211T161600Z/#' "$f"; done && { [ ! -d /etc/apt/apt.conf.d ] || echo 'Acquire::Check-Valid-Until "false";' > /etc/apt/apt.conf.d/99vetted-snapshot; }

ARG GPT_SOVITS_SHA=6d51ffceafbf240145619af4c92408a6e54b7924

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_BREAK_SYSTEM_PACKAGES=1 \
    HF_HUB_ENABLE_HF_TRANSFER=1 \
    HF_HUB_DISABLE_TELEMETRY=1 \
    TOKENIZERS_PARALLELISM=false \
    GPT_SOVITS_DIR=/opt/gpt-sovits \
    PYTHONPATH=/opt/gpt-sovits \
    is_half=True \
    version=v2ProPlus

# git: clone upstream; ffmpeg + libsndfile: audio I/O; build tools: opencc / pyopenjtalk.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        git ffmpeg libsndfile1 libsndfile1-dev ca-certificates \
        build-essential cmake ninja-build pkg-config \
    && rm -rf /var/lib/apt/lists/*

# Clone the official repo and check out the pinned SHA. Do not clone a floating main.
RUN git clone https://github.com/RVC-Boss/GPT-SoVITS.git ${GPT_SOVITS_DIR} \
    && cd ${GPT_SOVITS_DIR} \
    && git checkout ${GPT_SOVITS_SHA} \
    && git rev-parse HEAD > /opt/gpt-sovits.commit \
    && test "$(cat /opt/gpt-sovits.commit)" = "${GPT_SOVITS_SHA}" \
    && rm -rf .git

# Keep the base image's torch stack frozen so we do not upgrade CUDA/torch at install time.
# Upstream requirements.txt starts with --no-binary=opencc, which compiles libopencc
# via /opt/conda/bin/cmake (a Python wrapper). Isolated pep517 builds then fail with
# "No module named 'cmake'". On x86_64 we install the manylinux wheel instead.
WORKDIR ${GPT_SOVITS_DIR}
COPY requirements.lock /vetted/requirements.lock
RUN [ -x /opt/conda/bin/python ] || { echo "vetted: /opt/conda/bin/python is not installed at this point; move the vetted lines below the step that installs it" >&2; exit 1; } && \
    if /opt/conda/bin/python -m pip --version >/dev/null 2>&1; then PIP_BREAK_SYSTEM_PACKAGES=1 /opt/conda/bin/python -m pip install --no-cache-dir --no-deps --require-hashes -r /vetted/requirements.lock; \
    else uv pip install --python /opt/conda/bin/python --break-system-packages --no-deps --require-hashes --no-config --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match -r /vetted/requirements.lock; fi && \
    sed -nE 's/^([A-Za-z0-9_.-]+==[^ ;\\]+).*/\1/p' /vetted/requirements.lock > /vetted/constraints.txt
ENV PIP_CONSTRAINT=/vetted/constraints.txt UV_CONSTRAINT=/vetted/constraints.txt
RUN pip freeze | grep -iE '^(torch|torchvision|torchaudio|triton|nvidia-[a-z0-9-]+)==' > /tmp/constraints.txt \
    && cat /tmp/constraints.txt \
    && grep -v '^--no-binary=opencc' requirements.txt > /tmp/gsv-requirements.txt \
    && PIP_CONSTRAINT= pip install -r /tmp/gsv-requirements.txt -c /tmp/constraints.txt

WORKDIR /app
COPY requirements.txt /app/requirements.txt
RUN pip install -r /app/requirements.txt -c /tmp/constraints.txt \
    && pip freeze > /app/requirements.lock \
    && python -c "import torch, torchaudio, runpod, transformers, pytorch_lightning, librosa, yaml; \
print('torch', torch.__version__, '| cuda', torch.version.cuda, \
'| python', __import__('sys').version.split()[0], \
'| runpod', runpod.__version__, \
'| gsv sha', open('/opt/gpt-sovits.commit').read().strip())"

COPY handler.py /app/handler.py
COPY src /app/src

# Official scripts import `text` / `feature_extractor` from GPT_SoVITS (same path the official UI injects via users.pth).
ENV PYTHONPATH=/opt/gpt-sovits:/opt/gpt-sovits/GPT_SoVITS:/opt/gpt-sovits/tools

# No secrets are baked in: HF_TOKEN / BUCKET_* come from Runpod secrets at runtime.
# Gradio WebUI is never started; the handler calls official scripts headlessly.
WORKDIR /app
CMD ["python", "-u", "/app/handler.py"]
