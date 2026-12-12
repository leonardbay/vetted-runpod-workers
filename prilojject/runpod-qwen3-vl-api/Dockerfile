# Headless Qwen3-VL OpenAI-compatible API worker for Runpod Serverless.
# No model weights are baked in: Qwen3-VL-4B-Instruct (~8.27 GiB) is downloaded
# at job start and cached on the network volume (/runpod-volume/qwen3-vl-api/models)
# when one is attached.
#
# Official Qwen3-VL code has no tags; the SHA below is documented for
# attribution and the official README / qwen-vl-utils pin. Inference runs
# through a released vLLM pin (not a git clone of floating main).
# Our GitHub release for the Hub must use targetCommitish=main.
#
# vLLM 0.34.0 official wheels target CUDA 13.0 + torch 2.14.0 (driver 580+).
# Do not upgrade torch after installing vLLM. Gradio / DashScope / web demos
# are never installed or started.

ARG BASE_IMAGE=nvidia/cuda:13.0.1-cudnn-runtime-ubuntu24.04
FROM ${BASE_IMAGE}

ARG QWEN3_VL_SHA=96588727e44c78b25ba03ea03b8e12f7e64fd0da
ARG VLLM_VERSION=0.34.0

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_BREAK_SYSTEM_PACKAGES=1 \
    HF_HUB_ENABLE_HF_TRANSFER=1 \
    HF_HUB_DISABLE_TELEMETRY=1 \
    TOKENIZERS_PARALLELISM=false \
    QWEN3_VL_SHA=${QWEN3_VL_SHA} \
    VLLM_VERSION=${VLLM_VERSION} \
    MODEL_ID=Qwen/Qwen3-VL-4B-Instruct \
    MODEL_REVISION=ebb281ec70b05090aa6165b016eac8ec08e71b17 \
    MAX_MODEL_LEN=16384 \
    MAX_PIXELS=1310720 \
    MIN_PIXELS=262144

# python3.12 is the Ubuntu 24.04 default (vLLM 0.34 requires Python >= 3.11).
# poppler is not used (PDF pages go through pypdfium2). git is not required at runtime.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates ffmpeg \
        python3 python3-venv python3-pip python3-dev \
    && ln -sf /usr/bin/python3 /usr/local/bin/python \
    && rm -rf /var/lib/apt/lists/* \
    && python -c "import sys; assert sys.version_info[:2] >= (3, 11), sys.version"

# Record the documented upstream SHA (code pin for README / attribution).
RUN printf '%s\n' "${QWEN3_VL_SHA}" > /opt/qwen3-vl.commit \
    && test "$(cat /opt/qwen3-vl.commit)" = "96588727e44c78b25ba03ea03b8e12f7e64fd0da"

# Use a venv so we do not fight the Debian pip install (no RECORD file).
RUN python -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH

# Stage 1: released vLLM 0.34.0, which pulls the matching torch 2.14.0+cu130
# wheel. Do not upgrade or reinstall torch after this.
WORKDIR /opt
RUN pip install --upgrade pip \
    && pip install "vllm==${VLLM_VERSION}" \
    && python -c "import vllm, torch, sys; assert vllm.__version__=='${VLLM_VERSION}', vllm.__version__; print('torch', torch.__version__, '| cuda', torch.version.cuda, '| vllm', vllm.__version__, '| python', sys.version.split()[0])" \
    && python -m pip freeze | grep -iE '^(torch|torchvision|torchaudio|triton|nvidia-[a-z0-9-]+)==' > /tmp/constraints.txt \
    && cat /tmp/constraints.txt

WORKDIR /app
COPY requirements.txt /app/requirements.txt
RUN python -m pip install -r /app/requirements.txt -c /tmp/constraints.txt \
    && python -m pip freeze > /app/requirements.lock \
    && python -c "import importlib.metadata as m,sys,torch,vllm,PIL,runpod; print('torch', torch.__version__, '| cuda', torch.version.cuda, '| vllm', vllm.__version__, '| python', sys.version.split()[0], '| runpod', runpod.__version__, '| qwen-vl-utils', m.version('qwen-vl-utils'), '| qwen3-vl sha', open('/opt/qwen3-vl.commit').read().strip()); assert m.version('qwen-vl-utils')=='0.0.14'"

COPY handler.py /app/handler.py
COPY src /app/src
COPY examples /app/examples

# No secrets are baked in: HF_TOKEN / BUCKET_* come from Runpod secrets at runtime.
# Gradio / official web demo / DashScope are never installed or started.
WORKDIR /app
CMD ["python", "-u", "/app/handler.py"]
