# Headless FramePack-F1 image-to-video worker for Runpod Serverless.
# No model weights are baked in: the useful F1 stack is ~39.9 GiB and is
# downloaded at job start, then cached on the network volume
# (/runpod-volume/framepack/models) when one is attached.
#
# Official Linux path: Python 3.10, torch from the cu126 wheel index,
# requirements as in lllyasviel/FramePack (diffusers==0.33.1,
# transformers==4.46.2, accelerate==1.6.0). Do not "upgrade" to cu128 / torch
# 2.7 for consistency with other workers. Gradio is in the upstream
# requirements but is NOT installed and is never imported.
#
# Official code has no useful tag (the `windows` tag is a Windows package,
# not a Linux pin, and predates F1). Pin the SHA below. This SHA is only
# the Docker pin; our GitHub release for the Hub must use targetCommitish=main.
ARG BASE_IMAGE=nvidia/cuda:12.6.3-cudnn-runtime-ubuntu22.04
FROM ${BASE_IMAGE}

ARG FRAMEPACK_SHA=97fe5dbe06ac1f337ece08935b1076a35eefeeb9

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_BREAK_SYSTEM_PACKAGES=1 \
    HF_HUB_ENABLE_HF_TRANSFER=1 \
    HF_HUB_DISABLE_TELEMETRY=1 \
    TOKENIZERS_PARALLELISM=false \
    FRAMEPACK_DIR=/opt/framepack \
    VARIANT=f1

# git: clone upstream; ffmpeg + libx264: torchvision.io.write_video MP4;
# python3.10 is the Ubuntu 22.04 default. libgl: opencv-contrib-python.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        git ffmpeg ca-certificates \
        python3 python3-venv python3-pip python3-dev \
        libgl1 libglib2.0-0 \
    && ln -sf /usr/bin/python3 /usr/local/bin/python \
    && rm -rf /var/lib/apt/lists/* \
    && python -c "import sys; assert sys.version_info[:2] == (3, 10), sys.version"

# Clone the official repo and check out the pinned SHA. Do not clone a floating
# main. Do not check out the `windows` tag. Drop .git after the pin.
RUN git clone https://github.com/lllyasviel/FramePack.git ${FRAMEPACK_DIR} \
    && cd ${FRAMEPACK_DIR} \
    && git checkout ${FRAMEPACK_SHA} \
    && git rev-parse HEAD > /opt/framepack.commit \
    && test "$(cat /opt/framepack.commit)" = "${FRAMEPACK_SHA}" \
    && rm -rf .git

# Use a venv so we do not fight the Debian pip install (no RECORD file).
RUN python -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH

# Official install: torch from https://download.pytorch.org/whl/cu126; here cu128 for Blackwell (see VETTED.md).
# The official Windows one-click package is CUDA 12.6 + PyTorch 2.6; pin 2.6.0.
WORKDIR ${FRAMEPACK_DIR}
RUN pip install --upgrade pip \
    && pip install torch==2.7.1 torchvision==0.22.1 torchaudio==2.7.1 \
        --index-url https://download.pytorch.org/whl/cu128 \
    && python -m pip freeze | grep -iE '^(torch|torchvision|torchaudio|triton|nvidia-[a-z0-9-]+)==' > /tmp/constraints.txt \
    && cat /tmp/constraints.txt

# Official FramePack requirements, minus Gradio (never installed, never imported).
# Do not upgrade these pins after this step.
RUN python -m pip install \
        accelerate==1.6.0 \
        diffusers==0.33.1 \
        transformers==4.46.2 \
        sentencepiece==0.2.0 \
        pillow==11.1.0 \
        av==12.1.0 \
        numpy==1.26.2 \
        scipy==1.12.0 \
        requests==2.31.0 \
        torchsde==0.2.6 \
        einops \
        opencv-contrib-python \
        safetensors \
        -c /tmp/constraints.txt \
    && python -m pip freeze | grep -iE '^(torch|torchvision|torchaudio|triton|nvidia-[a-z0-9-]+)==' > /tmp/constraints.txt \
    && python -c "import gradio" 2>/dev/null && { echo 'ERROR: gradio must not be installed'; exit 1; } || true

WORKDIR /app
COPY requirements.txt /app/requirements.txt
RUN python -m pip install -r /app/requirements.txt -c /tmp/constraints.txt \
    && python -m pip freeze > /app/requirements.lock \
    && python -c "import sys,torch,torchvision,diffusers,transformers,accelerate,PIL,runpod; assert 'gradio' not in sys.modules; print('torch', torch.__version__, '| cuda', torch.version.cuda, '| diffusers', diffusers.__version__, '| transformers', transformers.__version__, '| python', sys.version.split()[0], '| runpod', runpod.__version__, '| framepack sha', open('/opt/framepack.commit').read().strip())"

COPY handler.py /app/handler.py
COPY src /app/src
COPY LICENSE.upstream LICENSE.hunyuan NOTICE /opt/licenses/

# No secrets are baked in: HF_TOKEN / BUCKET_* come from Runpod secrets at runtime.
# The official Gradio demos are never started; the handler wraps official worker().
# Weights (~39.9 GiB useful) are not baked; they are cached on the volume at runtime.
WORKDIR /app
ENV PYTHONPATH=/opt/framepack:/app
CMD ["python", "-u", "/app/handler.py"]
