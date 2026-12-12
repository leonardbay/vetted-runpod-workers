# Runpod Serverless worker for Tremor — natural-language search over body-worn motion.
#
# Keep the IMAGE as small as possible: the Hub validator pod pulls at only ~8 MB/s, and startup
# time scales with image size. So don't bake the weights, download them on the first request
# (hf_transfer for speed), covered by tests.json's timeout. Slim base; torch's cu124 wheels bring
# the CUDA runtime. Tremor is STANDALONE (no fusion_embedding install). The frozen UniMTS encoder
# code (model.py::ST_GCN_18, torch+numpy only) is git-cloned to /UniMTS; its weights and the Qwen
# base download from the hub on first load.
FROM python:3.11-slim@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34
RUN { [ -s /etc/ssl/certs/ca-certificates.crt ] || ! command -v apt-get >/dev/null || { apt-get update && apt-get install -y --no-install-recommends ca-certificates && rm -rf /var/lib/apt/lists/*; }; } && for f in /etc/apt/sources.list /etc/apt/sources.list.d/ubuntu.sources /etc/apt/sources.list.d/debian.sources; do [ ! -f "$f" ] || sed -i -E 's#https?://(archive|security)\.ubuntu\.com/ubuntu/?#http://snapshot.ubuntu.com/ubuntu/20261211T161600Z/#; s#https?://(deb|security)\.debian\.org/debian-security/?#http://snapshot.debian.org/archive/debian-security/20261211T161600Z/#; s#https?://deb\.debian\.org/debian/?#http://snapshot.debian.org/archive/debian/20261211T161600Z/#' "$f"; done && { [ ! -d /etc/apt/apt.conf.d ] || echo 'Acquire::Check-Valid-Until "false";' > /etc/apt/apt.conf.d/99vetted-snapshot; }

ENV PYTHONUNBUFFERED=1 \
    DEBIAN_FRONTEND=noninteractive \
    HF_HUB_ENABLE_HF_TRANSFER=1 \
    UNIMTS_REPO=/UniMTS

RUN apt-get update && apt-get install -y --no-install-recommends \
        git && \
    rm -rf /var/lib/apt/lists/*

COPY requirements.lock /vetted/requirements.lock
RUN [ -x /usr/local/bin/python ] || { echo "vetted: /usr/local/bin/python is not installed at this point; move the vetted lines below the step that installs it" >&2; exit 1; } && \
    if /usr/local/bin/python -m pip --version >/dev/null 2>&1; then PIP_BREAK_SYSTEM_PACKAGES=1 /usr/local/bin/python -m pip install --no-cache-dir --no-deps --require-hashes -r /vetted/requirements.lock; \
    else uv pip install --python /usr/local/bin/python --break-system-packages --no-deps --require-hashes -r /vetted/requirements.lock; fi && \
    sed -nE 's/^([A-Za-z0-9_.-]+==[^ ;\\]+).*/\1/p' /vetted/requirements.lock > /vetted/constraints.txt
ENV PIP_CONSTRAINT=/vetted/constraints.txt UV_CONSTRAINT=/vetted/constraints.txt
RUN pip install --no-cache-dir torch==2.7.1 torchvision==0.22.1 \
        --index-url https://download.pytorch.org/whl/cu128 && \
    pip install --no-cache-dir \
        runpod numpy "transformers>=4.46" huggingface_hub hf_transfer accelerate \
        safetensors einops

RUN git init /UniMTS && git -C /UniMTS fetch --depth 1 https://github.com/xiyuanzh/UniMTS 656fcdab7eee17d5b4158acf98fa348f74ce29a6 && git -C /UniMTS checkout FETCH_HEAD

COPY inference.py /inference.py
COPY .runpod/handler.py /handler.py

CMD ["python", "-u", "/handler.py"]
