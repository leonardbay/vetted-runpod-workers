FROM pytorch/pytorch:2.5.0-cuda12.4-cudnn9-runtime@sha256:f785805521b2f224f5b6ce422a3e6f9cd581aca06599885f45902a7ea45791f6
RUN for f in /etc/apt/sources.list /etc/apt/sources.list.d/ubuntu.sources /etc/apt/sources.list.d/debian.sources; do [ ! -f "$f" ] || sed -i -E 's#https?://(archive|security)\.ubuntu\.com/ubuntu/?#http://snapshot.ubuntu.com/ubuntu/20261211T161600Z/#; s#https?://(deb|security)\.debian\.org/debian-security/?#http://snapshot.debian.org/archive/debian-security/20261211T161600Z/#; s#https?://deb\.debian\.org/debian/?#http://snapshot.debian.org/archive/debian/20261211T161600Z/#' "$f"; done && { [ ! -d /etc/apt/apt.conf.d ] || echo 'Acquire::Check-Valid-Until "false";' > /etc/apt/apt.conf.d/99vetted-snapshot; }

WORKDIR /workspace

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HUGGINGFACE_HUB_CACHE=/workspace/.cache/huggingface \
    HF_HUB_ENABLE_HF_TRANSFER=1 \
    DISABLE_SDP_FASTPATH=0 \
    PYTHONPATH=/workspace/src

RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir -p /workspace/.cache/huggingface

COPY builder/requirements.txt /tmp/requirements.txt
ARG PYTORCH_INDEX_URL=https://download.pytorch.org/whl/cu128
COPY requirements.lock /vetted/requirements.lock
RUN [ -x /opt/conda/bin/python ] || { echo "vetted: /opt/conda/bin/python is not installed at this point; move the vetted lines below the step that installs it" >&2; exit 1; } && \
    if /opt/conda/bin/python -m pip --version >/dev/null 2>&1; then PIP_BREAK_SYSTEM_PACKAGES=1 /opt/conda/bin/python -m pip install --no-cache-dir --no-deps --require-hashes -r /vetted/requirements.lock; \
    else uv pip install --python /opt/conda/bin/python --break-system-packages --no-deps --require-hashes --no-config --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match -r /vetted/requirements.lock; fi && \
    sed -nE 's/^([A-Za-z0-9_.-]+==[^ ;\\]+).*/\1/p' /vetted/requirements.lock > /vetted/constraints.txt
ENV PIP_CONSTRAINT=/vetted/constraints.txt UV_CONSTRAINT=/vetted/constraints.txt
RUN pip install --upgrade pip \
    && pip install --no-cache-dir --index-url ${PYTORCH_INDEX_URL} \
        torch==2.7.1 torchvision==0.22.1 torchaudio==2.7.1 \
    && pip install --no-cache-dir nvidia-cuda-nvrtc-cu12==12.8.61 \
    && pip install --no-cache-dir -r /tmp/requirements.txt

COPY src ./src
COPY rp_handler.py ./rp_handler.py
COPY test_input.json ./test_input.json

CMD ["python", "-u", "rp_handler.py"]
