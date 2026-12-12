FROM runpod/pytorch:2.0.1-py3.10-cuda11.8.0-devel-ubuntu22.04@sha256:b92b57c08bc4f8d5a0bb069018c3f49d20c7209c40dbeb44ccf8b472155821f3
RUN for f in /etc/apt/sources.list /etc/apt/sources.list.d/ubuntu.sources /etc/apt/sources.list.d/debian.sources; do [ ! -f "$f" ] || sed -i -E 's#https?://(archive|security)\.ubuntu\.com/ubuntu/?#http://snapshot.ubuntu.com/ubuntu/20261211T161600Z/#; s#https?://(deb|security)\.debian\.org/debian-security/?#http://snapshot.debian.org/archive/debian-security/20261211T161600Z/#; s#https?://deb\.debian\.org/debian/?#http://snapshot.debian.org/archive/debian/20261211T161600Z/#' "$f"; done && { [ ! -d /etc/apt/apt.conf.d ] || echo 'Acquire::Check-Valid-Until "false";' > /etc/apt/apt.conf.d/99vetted-snapshot; }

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

RUN pip install --upgrade pip && \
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