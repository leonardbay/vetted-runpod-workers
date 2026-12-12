ARG VERSION=server-cuda
FROM fishaudio/fish-speech:server-cuda@sha256:b5d72a2f39aa3e08c897140c5f381171d2aac57779cb3ef416a0324b445772a0

USER root
RUN for f in /etc/apt/sources.list /etc/apt/sources.list.d/ubuntu.sources /etc/apt/sources.list.d/debian.sources; do [ ! -f "$f" ] || sed -i -E 's#https?://(archive|security)\.ubuntu\.com/ubuntu/?#http://snapshot.ubuntu.com/ubuntu/20261211T161600Z/#; s#https?://(deb|security)\.debian\.org/debian-security/?#http://snapshot.debian.org/archive/debian-security/20261211T161600Z/#; s#https?://deb\.debian\.org/debian/?#http://snapshot.debian.org/archive/debian/20261211T161600Z/#' "$f"; done && { [ ! -d /etc/apt/apt.conf.d ] || echo 'Acquire::Check-Valid-Until "false";' > /etc/apt/apt.conf.d/99vetted-snapshot; }
WORKDIR /app

# 1. Install curl AND python3-venv (which is required by the HF CLI installer)
RUN apt-get update && apt-get install -y curl python3-venv && \
    rm -rf /var/lib/apt/lists/* && \
    /app/.venv/bin/python3 -m ensurepip --upgrade && \
    /app/.venv/bin/python3 -m pip install --no-cache-dir runpod && \
    /app/.venv/bin/python3 -m pip install --no-cache-dir torch==2.8.0+cu128 torchaudio==2.8.0+cu128 --index-url https://download.pytorch.org/whl/cu128 && \
    curl -LsSf https://hf.co/cli/install.sh | bash
COPY requirements.lock /vetted/requirements.lock
RUN [ -x /app/.venv/bin/python ] || { echo "vetted: /app/.venv/bin/python is not installed at this point; move the vetted lines below the step that installs it" >&2; exit 1; } && \
    if /app/.venv/bin/python -m pip --version >/dev/null 2>&1; then PIP_BREAK_SYSTEM_PACKAGES=1 /app/.venv/bin/python -m pip install --no-cache-dir --no-deps --require-hashes --force-reinstall -r /vetted/requirements.lock; \
    else uv pip install --python /app/.venv/bin/python --break-system-packages --no-deps --require-hashes --no-config --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match --force-reinstall -r /vetted/requirements.lock; fi && \
    sed -nE 's/^([A-Za-z0-9_.-]+==[^ ;\\]+).*/\1/p' /vetted/requirements.lock > /vetted/constraints.txt
ENV PIP_CONSTRAINT=/vetted/constraints.txt UV_CONSTRAINT=/vetted/constraints.txt
    
# 2. Add the HF CLI binary to your PATH
ENV PATH="/root/.local/bin:${PATH}"

# 3. Download the model 
RUN hf download fishaudio/s2-pro --revision 1de9996b6be38b745688de084d87a5633f714e4e \
    --local-dir /app/checkpoints/s2-pro

# 4. Copy your local files
COPY ./src /app/src
RUN chmod +x /app/src/run.sh

# 5. Environment setup
ENV PYTHONPATH="/app:/app/src"

ENTRYPOINT ["/app/src/run.sh"]