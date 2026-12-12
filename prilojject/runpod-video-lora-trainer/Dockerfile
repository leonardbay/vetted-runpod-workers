# Video LoRA trainer (Wan 2.1 / Wan 2.2) for Runpod Serverless, built on kohya-ss/musubi-tuner.
# No model weights are baked in: checkpoints are downloaded at job start and cached on the
# network volume (/runpod-volume/video-lora/models) when one is attached.
ARG BASE_IMAGE=pytorch/pytorch:2.14.1-cuda13.0-cudnn9-runtime@sha256:3c0b174a1339193a5bcc4b37d737c9f5ca3c4782a2293d3888e4271367eddf44
FROM ${BASE_IMAGE}
RUN { [ -s /etc/ssl/certs/ca-certificates.crt ] || ! command -v apt-get >/dev/null || { apt-get update && apt-get install -y --no-install-recommends ca-certificates && rm -rf /var/lib/apt/lists/*; }; } && for f in /etc/apt/sources.list /etc/apt/sources.list.d/ubuntu.sources /etc/apt/sources.list.d/debian.sources; do [ ! -f "$f" ] || sed -i -E 's#https?://(archive|security)\.ubuntu\.com/ubuntu/?#http://snapshot.ubuntu.com/ubuntu/20261211T161600Z/#; s#https?://(deb|security)\.debian\.org/debian-security/?#http://snapshot.debian.org/archive/debian-security/20261211T161600Z/#; s#https?://deb\.debian\.org/debian/?#http://snapshot.debian.org/archive/debian/20261211T161600Z/#' "$f"; done && { [ ! -d /etc/apt/apt.conf.d ] || echo 'Acquire::Check-Valid-Until "false";' > /etc/apt/apt.conf.d/99vetted-snapshot; }

ARG MUSUBI_TUNER_REF=f8a1b03794a49239a3539015075f5123d6c07d66

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_BREAK_SYSTEM_PACKAGES=1 \
    HF_HUB_ENABLE_HF_TRANSFER=1 \
    HF_HUB_DISABLE_TELEMETRY=1 \
    TOKENIZERS_PARALLELISM=false \
    MUSUBI_TUNER_DIR=/opt/musubi-tuner

# git: clone musubi-tuner; ffmpeg: video decode; libgl1/libglib2.0-0: opencv; build-essential: bnb/av.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        git ffmpeg ca-certificates libgl1 libglib2.0-0 build-essential \
    && rm -rf /var/lib/apt/lists/*

# kohya-ss/musubi-tuner v0.3.6, by its commit. Keep the
# base image's torch stack frozen so we do not upgrade CUDA/torch at install time.
COPY requirements.lock /vetted/requirements.lock
RUN [ -x /usr/bin/python ] || { echo "vetted: /usr/bin/python is not installed at this point; move the vetted lines below the step that installs it" >&2; exit 1; } && \
    if /usr/bin/python -m pip --version >/dev/null 2>&1; then PIP_BREAK_SYSTEM_PACKAGES=1 /usr/bin/python -m pip install --no-cache-dir --no-deps --require-hashes -r /vetted/requirements.lock; \
    else uv pip install --python /usr/bin/python --break-system-packages --no-deps --require-hashes --no-config --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match -r /vetted/requirements.lock; fi && \
    sed -nE 's/^([A-Za-z0-9_.-]+==[^ ;\\]+).*/\1/p' /vetted/requirements.lock > /vetted/constraints.txt
ENV PIP_CONSTRAINT=/vetted/constraints.txt UV_CONSTRAINT=/vetted/constraints.txt
RUN git init ${MUSUBI_TUNER_DIR} \
    && git -C ${MUSUBI_TUNER_DIR} fetch --depth 1 https://github.com/kohya-ss/musubi-tuner.git ${MUSUBI_TUNER_REF} \
    && git -C ${MUSUBI_TUNER_DIR} checkout FETCH_HEAD \
    && cd ${MUSUBI_TUNER_DIR} && git rev-parse HEAD > /opt/musubi-tuner.commit \
    && pip freeze | grep -iE '^(torch|torchvision|torchaudio|triton|nvidia-[a-z0-9-]+)==' > /tmp/constraints.txt \
    && cat /tmp/constraints.txt \
    && pip install -e . -c /tmp/constraints.txt \
    && rm -rf .git

WORKDIR /app
COPY requirements.txt /app/requirements.txt
RUN pip install -r /app/requirements.txt -c /tmp/constraints.txt \
    && pip freeze > /app/requirements.lock \
    && python -c "import torch, musubi_tuner, accelerate, bitsandbytes, runpod, av; \
print('torch', torch.__version__, '| musubi commit', open('/opt/musubi-tuner.commit').read().strip(), \
'| accelerate', accelerate.__version__, '| bnb', bitsandbytes.__version__, '| runpod', runpod.__version__, '| av', av.__version__)"

# accelerate default config: single GPU, no prompts at runtime.
RUN mkdir -p /root/.cache/huggingface/accelerate && printf '%s\n' \
    'compute_environment: LOCAL_MACHINE' 'distributed_type: "NO"' 'downcast_bf16: "no"' \
    'machine_rank: 0' 'main_training_function: main' 'mixed_precision: fp16' 'num_machines: 1' \
    'num_processes: 1' 'rdzv_backend: static' 'same_network: true' 'use_cpu: false' \
    > /root/.cache/huggingface/accelerate/default_config.yaml

COPY handler.py /app/handler.py
COPY src /app/src

# No secrets are baked in: HF_TOKEN / BUCKET_* come from Runpod secrets at runtime.
CMD ["python", "-u", "/app/handler.py"]
