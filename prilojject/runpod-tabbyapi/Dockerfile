# Headless TabbyAPI (ExLlamaV3) worker for Runpod Serverless.
# Official web UI is never started. TabbyAPI binds 127.0.0.1:5000 only.
#
# Weights are NOT baked in. The default model (turboderp/Qwen3-8B-exl3,
# revision 4.0bpw / SHA 1fd66d10…, ~4.849 GiB, Apache-2.0) is downloaded
# at runtime and cached on a network volume when one is attached
# (/runpod-volume/tabbyapi/models).
#
# TabbyAPI has no tags; pin the upstream commit below. Our GitHub release
# for the Hub must use targetCommitish=main (not this SHA).
# Do not use the floating ghcr.io/theroyallab/tabbyapi:latest image as a pin.
ARG BASE_IMAGE=nvidia/cuda:12.8.1-cudnn-runtime-ubuntu24.04
FROM ${BASE_IMAGE}

ARG TABBYAPI_SHA=47281587fafbd69e50aaf77c7626f390811126b6

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_BREAK_SYSTEM_PACKAGES=1 \
    HF_HUB_ENABLE_HF_TRANSFER=1 \
    HF_HUB_DISABLE_TELEMETRY=1 \
    TOKENIZERS_PARALLELISM=false \
    TABBYAPI_SHA=${TABBYAPI_SHA} \
    TABBYAPI_HOME=/opt/tabbyAPI \
    MODEL_ID=turboderp/Qwen3-8B-exl3 \
    MODEL_REVISION=1fd66d10f8fbdf071a0ff35842a2d1bf0df94b45 \
    MAX_SEQ_LEN=4096 \
    CACHE_SIZE=4096 \
    TABBYAPI_HOST=127.0.0.1

# python3.12 is the Ubuntu 24.04 default. python3.12-dev + build-essential
# are required for Triton's runtime JIT (TabbyAPI issue #453). git is only
# used to clone the pinned TabbyAPI SHA, not at runtime.
# Do not add Gradio, vLLM, ExLlamaV2, TensorRT-LLM, or the infinity-emb extra.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates curl git \
        build-essential \
        python3 python3-venv python3-pip python3.12-dev \
    && ln -sf /usr/bin/python3 /usr/local/bin/python \
    && rm -rf /var/lib/apt/lists/* \
    && python -c "import sys; assert sys.version_info[:2] == (3, 12), sys.version"

RUN git clone https://github.com/theroyallab/tabbyAPI.git /opt/tabbyAPI \
    && git -C /opt/tabbyAPI checkout ${TABBYAPI_SHA} \
    && git -C /opt/tabbyAPI rev-parse HEAD > /opt/tabbyapi.commit \
    && test "$(cat /opt/tabbyapi.commit)" = "47281587fafbd69e50aaf77c7626f390811126b6" \
    && rm -rf /opt/tabbyAPI/.git

# venv so we do not fight the Debian pip install (no RECORD file).
RUN python -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH

# Official TabbyAPI extra `cu12` on this SHA installs torch 2.9.0+cu128 and
# exllamav3 1.6.7 (official wheels). Do not upgrade torch afterwards.
# Do not install .[extras] (infinity-emb) or .[cu13] / .[rocm] in v1.
WORKDIR /opt/tabbyAPI
RUN pip install --upgrade pip \
    && pip install .[cu12] \
    && python -m pip freeze | grep -iE '^(torch|triton|nvidia-[a-z0-9-]+)==' > /tmp/constraints.txt \
    && cat /tmp/constraints.txt \
    && python -c "import torch, importlib.metadata as m,sys; \
v=m.version('exllamav3'); tv=torch.__version__; \
assert tv.startswith('2.9.0'), tv; \
assert '1.6.7' in v, v; \
print('torch', tv, '| cuda', torch.version.cuda, '| exllamav3', v, '| python', sys.version.split()[0])"

WORKDIR /app
COPY requirements.txt /app/requirements.txt
RUN python -m pip install -r /app/requirements.txt -c /tmp/constraints.txt \
    && python -m pip freeze > /app/requirements.lock \
    && python -c "import importlib.metadata as m,sys,torch,runpod; \
print('torch', torch.__version__, '| cuda', torch.version.cuda, \
'| exllamav3', m.version('exllamav3'), \
'| python', sys.version.split()[0], \
'| runpod', runpod.__version__, \
'| tabbyapi sha', open('/opt/tabbyapi.commit').read().strip())"

COPY handler.py /app/handler.py
COPY src /app/src
COPY LICENSE /app/LICENSE
COPY NOTICE /app/NOTICE

# No secrets are baked in: HF_TOKEN comes from a Runpod secret at runtime if needed
# (the default model is public). Port 5000 is not published. The Gradio stack / web_ui
# / TensorRT-LLM / ExLlamaV2 are never installed or started.
WORKDIR /app
CMD ["python", "-u", "/app/handler.py"]
