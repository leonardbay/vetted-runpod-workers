FROM runpod/pytorch:2.0.1-py3.10-cuda11.8.0-devel-ubuntu22.04@sha256:b92b57c08bc4f8d5a0bb069018c3f49d20c7209c40dbeb44ccf8b472155821f3
RUN { [ -s /etc/ssl/certs/ca-certificates.crt ] || ! command -v apt-get >/dev/null || { apt-get update && apt-get install -y --no-install-recommends ca-certificates && rm -rf /var/lib/apt/lists/*; }; } && for f in /etc/apt/sources.list /etc/apt/sources.list.d/ubuntu.sources /etc/apt/sources.list.d/debian.sources; do [ ! -f "$f" ] || sed -i -E 's#https?://(archive|security)\.ubuntu\.com/ubuntu/?#http://snapshot.ubuntu.com/ubuntu/20261211T161600Z/#; s#https?://(deb|security)\.debian\.org/debian-security/?#http://snapshot.debian.org/archive/debian-security/20261211T161600Z/#; s#https?://deb\.debian\.org/debian/?#http://snapshot.debian.org/archive/debian/20261211T161600Z/#' "$f"; done && { [ ! -d /etc/apt/apt.conf.d ] || echo 'Acquire::Check-Valid-Until "false";' > /etc/apt/apt.conf.d/99vetted-snapshot; }

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    WORKSPACE_DIR=/app \
    MODE_TO_RUN=pod \
    OMNIPARSER_HOST=0.0.0.0 \
    OMNIPARSER_PORT=8000

ARG OMNIPARSER_MODEL_REPO=microsoft/OmniParser-v2.0

WORKDIR ${WORKSPACE_DIR}

RUN apt-get update --yes --quiet && \
    DEBIAN_FRONTEND=noninteractive apt-get install --yes --quiet --no-install-recommends \
    curl \
    ffmpeg \
    libglib2.0-0 \
    libgl1 \
    openssh-server && \
    rm -rf /var/lib/apt/lists/*

COPY requirements-runpod.txt ./requirements-runpod.txt

COPY requirements.lock /vetted/requirements.lock
RUN [ -x /usr/bin/python ] || { echo "vetted: /usr/bin/python is not installed at this point; move the vetted lines below the step that installs it" >&2; exit 1; } && \
    if /usr/bin/python -m pip --version >/dev/null 2>&1; then PIP_BREAK_SYSTEM_PACKAGES=1 /usr/bin/python -m pip install --no-cache-dir --no-deps --require-hashes -r /vetted/requirements.lock; \
    else uv pip install --python /usr/bin/python --break-system-packages --no-deps --require-hashes --no-config --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match -r /vetted/requirements.lock; fi && \
    sed -nE 's/^([A-Za-z0-9_.-]+==[^ ;\\]+).*/\1/p' /vetted/requirements.lock > /vetted/constraints.txt
ENV PIP_CONSTRAINT=/vetted/constraints.txt UV_CONSTRAINT=/vetted/constraints.txt
RUN pip install --upgrade pip && \
    pip install torch==2.7.1 torchvision==0.22.1 --index-url https://download.pytorch.org/whl/cu128 && \
    pip install -r requirements-runpod.txt

COPY . .

RUN rm -rf weights/icon_detect weights/icon_caption weights/icon_caption_florence && \
    mkdir -p weights && \
    huggingface-cli download ${OMNIPARSER_MODEL_REPO} --revision 6600256cb0f1b07651e3bc86166196307bad7e2d --local-dir weights --repo-type model --include "icon_detect/*" && \
    huggingface-cli download ${OMNIPARSER_MODEL_REPO} --revision 6600256cb0f1b07651e3bc86166196307bad7e2d --local-dir weights --repo-type model --include "icon_caption/*" && \
    mv weights/icon_caption weights/icon_caption_florence && \
    chmod +x /app/start.sh

EXPOSE 8000

CMD ["/app/start.sh"]