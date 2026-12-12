# Multi-model LoRA trainer for Runpod Serverless, built on tdrussell/diffusion-pipe.
# No model weights are baked in: checkpoints are downloaded at job start and cached on
# the network volume (/runpod-volume/diffusion-pipe/models) when one is attached.
#
# Upstream has no release tags; pin an explicit SHA (never a floating main). This SHA is
# only the Docker pin — our GitHub release for the Hub must use targetCommitish=main.
ARG BASE_IMAGE=pytorch/pytorch:2.9.0-cuda12.8-cudnn9-runtime@sha256:f0ca81b440e252399d9954a45b616ee2540959466aacf3dfc3f856691eee66e8
FROM ${BASE_IMAGE}
RUN { [ -s /etc/ssl/certs/ca-certificates.crt ] || ! command -v apt-get >/dev/null || { apt-get update && apt-get install -y --no-install-recommends ca-certificates && rm -rf /var/lib/apt/lists/*; }; } && for f in /etc/apt/sources.list /etc/apt/sources.list.d/ubuntu.sources /etc/apt/sources.list.d/debian.sources; do [ ! -f "$f" ] || sed -i -E 's#https?://(archive|security)\.ubuntu\.com/ubuntu/?#http://snapshot.ubuntu.com/ubuntu/20261211T161600Z/#; s#https?://(deb|security)\.debian\.org/debian-security/?#http://snapshot.debian.org/archive/debian-security/20261211T161600Z/#; s#https?://deb\.debian\.org/debian/?#http://snapshot.debian.org/archive/debian/20261211T161600Z/#' "$f"; done && { [ ! -d /etc/apt/apt.conf.d ] || echo 'Acquire::Check-Valid-Until "false";' > /etc/apt/apt.conf.d/99vetted-snapshot; }

ARG DIFFUSION_PIPE_SHA=c114c67eef87ef3a16eb82e4bb24c8ef700c26e4

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_BREAK_SYSTEM_PACKAGES=1 \
    HF_HUB_ENABLE_HF_TRANSFER=1 \
    HF_HUB_DISABLE_TELEMETRY=1 \
    TOKENIZERS_PARALLELISM=false \
    DIFFUSION_PIPE_DIR=/opt/diffusion-pipe

# git: clone diffusion-pipe + submodules; ffmpeg: video decode; libgl/libglib: opencv;
# build-essential + ninja: Deepspeed / optional flash-attn JIT.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        git ffmpeg ca-certificates libgl1 libglib2.0-0 build-essential ninja-build \
    && rm -rf /var/lib/apt/lists/*

# Clone the repo, check out the pinned SHA, then init submodules (ComfyUI, HunyuanVideo, …).
# --depth 1 on submodules keeps the image smaller. Do not clone a floating main.
RUN git clone https://github.com/tdrussell/diffusion-pipe.git ${DIFFUSION_PIPE_DIR} \
    && cd ${DIFFUSION_PIPE_DIR} \
    && git checkout ${DIFFUSION_PIPE_SHA} \
    && git rev-parse HEAD > /opt/diffusion-pipe.commit \
    && test "$(cat /opt/diffusion-pipe.commit)" = "${DIFFUSION_PIPE_SHA}" \
    && git submodule update --init --recursive --depth 1 \
    && rm -rf .git submodules/*/.git

# Keep the base image's torch stack frozen so we do not upgrade CUDA/torch at install time.
WORKDIR ${DIFFUSION_PIPE_DIR}
COPY requirements.lock /vetted/requirements.lock
RUN [ -x /opt/conda/bin/python ] || { echo "vetted: /opt/conda/bin/python is not installed at this point; move the vetted lines below the step that installs it" >&2; exit 1; } && \
    if /opt/conda/bin/python -m pip --version >/dev/null 2>&1; then PIP_BREAK_SYSTEM_PACKAGES=1 /opt/conda/bin/python -m pip install --no-cache-dir --no-deps --require-hashes -r /vetted/requirements.lock; \
    else uv pip install --python /opt/conda/bin/python --break-system-packages --no-deps --require-hashes --no-config --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match -r /vetted/requirements.lock; fi && \
    sed -nE 's/^([A-Za-z0-9_.-]+==[^ ;\\]+).*/\1/p' /vetted/requirements.lock > /vetted/constraints.txt
ENV PIP_CONSTRAINT=/vetted/constraints.txt UV_CONSTRAINT=/vetted/constraints.txt
RUN pip freeze | grep -iE '^(torch|torchvision|torchaudio|triton|nvidia-[a-z0-9-]+)==' > /tmp/constraints.txt \
    && cat /tmp/constraints.txt \
    && pip install -r requirements.txt -c /tmp/constraints.txt

# flash-attn is optional: some models need it. Prefer a wheel; if the build fails, the
# image still ships and those models return a clear runtime error.
RUN pip install flash-attn --no-build-isolation -c /tmp/constraints.txt \
    || echo "WARN: flash-attn could not be installed; models that require it will error at runtime"

WORKDIR /app
COPY requirements.txt /app/requirements.txt
RUN pip install -r /app/requirements.txt -c /tmp/constraints.txt \
    && pip freeze > /app/requirements.lock \
    && python -c "import torch, deepspeed, runpod, diffusers, transformers, peft; \
print('torch', torch.__version__, '| cuda', torch.version.cuda, \
'| python', __import__('sys').version.split()[0], \
'| deepspeed', deepspeed.__version__, '| runpod', runpod.__version__, \
'| pipe sha', open('/opt/diffusion-pipe.commit').read().strip())"

COPY handler.py /app/handler.py
COPY src /app/src
COPY scripts/patch_diffusion_pipe.py /tmp/patch_diffusion_pipe.py
RUN python /tmp/patch_diffusion_pipe.py && rm /tmp/patch_diffusion_pipe.py


# No secrets are baked in: HF_TOKEN / BUCKET_* come from Runpod secrets at runtime.
CMD ["python", "-u", "/app/handler.py"]
