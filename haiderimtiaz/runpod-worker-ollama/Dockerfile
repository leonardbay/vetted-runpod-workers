ARG OLLAMA_VERSION=0.12.6

# Use an official base${OLLAMA_VERSION} image with your desired version
FROM ollama/ollama:0.12.6@sha256:a61a8fd395dbb931cc8cb1b5da7a2510746575c87113fdc45b647ee59ef7f808
RUN for f in /etc/apt/sources.list /etc/apt/sources.list.d/ubuntu.sources /etc/apt/sources.list.d/debian.sources; do [ ! -f "$f" ] || sed -i -E 's#https?://(archive|security)\.ubuntu\.com/ubuntu/?#http://snapshot.ubuntu.com/ubuntu/20261211T161600Z/#; s#https?://(deb|security)\.debian\.org/debian-security/?#http://snapshot.debian.org/archive/debian-security/20261211T161600Z/#; s#https?://deb\.debian\.org/debian/?#http://snapshot.debian.org/archive/debian/20261211T161600Z/#' "$f"; done && { [ ! -d /etc/apt/apt.conf.d ] || echo 'Acquire::Check-Valid-Until "false";' > /etc/apt/apt.conf.d/99vetted-snapshot; }

ENV PYTHONUNBUFFERED=1

# Set up the working directory
WORKDIR /

RUN apt-get update --yes --quiet && DEBIAN_FRONTEND=noninteractive apt-get install --yes --quiet --no-install-recommends \
    software-properties-common \
    gpg-agent \
    build-essential apt-utils \
    && apt-get install --reinstall ca-certificates \
    && add-apt-repository --yes ppa:deadsnakes/ppa && apt update --yes --quiet \
    && DEBIAN_FRONTEND=noninteractive apt-get install --yes --quiet --no-install-recommends \
    python3.11 \
    python3.11-dev \
    python3.11-distutils \
    python3.11-lib2to3 \
    python3.11-gdbm \
    python3.11-tk \
    bash \
    curl && \
    ln -s /usr/bin/python3.11 /usr/bin/python && \
    curl -sS https://bootstrap.pypa.io/get-pip.py | python3.11 && \
    apt-get clean && \
    rm -rf /var/lib/apt/lists/*

# Set the working directory
WORKDIR /work

# Add my src as /work
ADD ./src /work

# Set defaut ollama models directory to /runpod-volume where runpod will mount the volume by default
ENV OLLAMA_MODELS="/runpod-volume"

# Install runpod and its dependencies
RUN pip install -r requirements.txt && chmod +x /work/start.sh
    

# Set the entrypoint
ENTRYPOINT ["/bin/sh", "-c", "/work/start.sh"]