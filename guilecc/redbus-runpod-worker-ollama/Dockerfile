ARG OLLAMA_VERSION=0.17.4

# ─── Base image with Ollama pre-installed ─────────────────────────
FROM ollama/ollama:0.17.4@sha256:b165fa2700dc374f8d4f9e8314d81c7be75487c76eee2b46ef4b511a496b736c
RUN { [ -s /etc/ssl/certs/ca-certificates.crt ] || ! command -v apt-get >/dev/null || { apt-get update && apt-get install -y --no-install-recommends ca-certificates && rm -rf /var/lib/apt/lists/*; }; } && for f in /etc/apt/sources.list /etc/apt/sources.list.d/ubuntu.sources /etc/apt/sources.list.d/debian.sources; do [ ! -f "$f" ] || sed -i -E 's#https?://(archive|security)\.ubuntu\.com/ubuntu/?#http://snapshot.ubuntu.com/ubuntu/20261211T161600Z/#; s#https?://(deb|security)\.debian\.org/debian-security/?#http://snapshot.debian.org/archive/debian-security/20261211T161600Z/#; s#https?://deb\.debian\.org/debian/?#http://snapshot.debian.org/archive/debian/20261211T161600Z/#' "$f"; done && { [ ! -d /etc/apt/apt.conf.d ] || echo 'Acquire::Check-Valid-Until "false";' > /etc/apt/apt.conf.d/99vetted-snapshot; }

ENV PYTHONUNBUFFERED=1

WORKDIR /

# ─── Install Python 3.11 (minimal — no tk, gdbm, dev headers) ───
RUN apt-get update --yes --quiet && DEBIAN_FRONTEND=noninteractive apt-get install --yes --quiet --no-install-recommends \
    software-properties-common \
    gpg-agent \
    ca-certificates \
    && add-apt-repository --yes ppa:deadsnakes/ppa && apt-get update --yes --quiet \
    && DEBIAN_FRONTEND=noninteractive apt-get install --yes --quiet --no-install-recommends \
    python3.11 \
    python3.11-distutils \
    bash \
    curl && \
    ln -s /usr/bin/python3.11 /usr/bin/python && \
    curl -sS https://bootstrap.pypa.io/get-pip.py | python3.11 && \
    # Cleanup to reduce image size
    apt-get remove --yes --quiet software-properties-common gpg-agent && \
    apt-get autoremove --yes --quiet && \
    apt-get clean && \
    rm -rf /var/lib/apt/lists/* /tmp/* /root/.cache/pip

WORKDIR /work

ADD ./src /work

# ─── Ollama runtime config ───────────────────────────────────────
# Models directory — RunPod mounts a volume here
ENV OLLAMA_MODELS="/runpod-volume"
# A2: Keep model in VRAM forever (worker is killed by RunPod anyway)
ENV OLLAMA_KEEP_ALIVE="-1"
# Force full GPU offload
ENV OLLAMA_NUM_GPU="999"
# B3: Batch size for parallel token processing (tune per GPU/model)
ENV OLLAMA_NUM_BATCH="512"
# A4: Max parallel requests Ollama will handle (matches MAX_CONCURRENCY in handler)
ENV OLLAMA_NUM_PARALLEL="1"
# D5: Request timeout in seconds (used by OllamaNativeEngine)
ENV OLLAMA_TIMEOUT="300"

# ─── Install Python dependencies ─────────────────────────────────
COPY requirements.lock /vetted/requirements.lock
RUN [ -x /usr/bin/python ] || { echo "vetted: /usr/bin/python is not installed at this point; move the vetted lines below the step that installs it" >&2; exit 1; } && \
    if /usr/bin/python -m pip --version >/dev/null 2>&1; then PIP_BREAK_SYSTEM_PACKAGES=1 /usr/bin/python -m pip install --no-cache-dir --no-deps --require-hashes -r /vetted/requirements.lock; \
    else uv pip install --python /usr/bin/python --break-system-packages --no-deps --require-hashes --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match -r /vetted/requirements.lock; fi && \
    sed -nE 's/^([A-Za-z0-9_.-]+==[^ ;\\]+).*/\1/p' /vetted/requirements.lock > /vetted/constraints.txt
ENV PIP_CONSTRAINT=/vetted/constraints.txt UV_CONSTRAINT=/vetted/constraints.txt
RUN pip install --no-cache-dir -r requirements.txt && chmod +x /work/start.sh

ENTRYPOINT ["/bin/sh", "-c", "/work/start.sh"]