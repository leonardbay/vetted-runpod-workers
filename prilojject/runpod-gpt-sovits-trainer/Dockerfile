# Headless GPT-SoVITS trainer for Runpod Serverless.
# No model weights are baked in: checkpoints are downloaded at job start and cached on
# the network volume (/runpod-volume/gpt-sovits/models) when one is attached.
#
# Upstream has no V5 tag; pin an explicit SHA of main (never a floating main, never the
# outdated June 2025 v2Pro release tag). This SHA is only the Docker pin — our GitHub release for
# the Hub must use targetCommitish=main.
ARG BASE_IMAGE=pytorch/pytorch:2.7.1-cuda12.8-cudnn9-runtime
FROM ${BASE_IMAGE}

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
RUN pip freeze | grep -iE '^(torch|torchvision|torchaudio|triton|nvidia-[a-z0-9-]+)==' > /tmp/constraints.txt \
    && cat /tmp/constraints.txt \
    && grep -v '^--no-binary=opencc' requirements.txt > /tmp/gsv-requirements.txt \
    && pip install -r /tmp/gsv-requirements.txt -c /tmp/constraints.txt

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
