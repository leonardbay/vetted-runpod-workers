# TokenSpeed serverless worker for Runpod
# Base image: official TokenSpeed release (Ubuntu 24.04, CUDA 13.0, torch 2.13)
FROM lightseekorg/tokenspeed:0.1.0@sha256:5fb16112494aa127cd9892abc80f50014080277be63d4b5b29c3dafae830206d

USER root
WORKDIR /

# Local weights cache used when no network volume is attached.
RUN mkdir -p /models /vetted && chown runner:runner /models /vetted

# Install as the runner user into ~/.local (like the base image installs
# TokenSpeed) so pip never tries to uninstall Debian-managed system packages
# (e.g. cryptography, which has no RECORD file and hard-fails the build).
USER runner
COPY requirements.lock /vetted/requirements.lock
RUN [ -x /usr/bin/python3 ] || { echo "vetted: /usr/bin/python3 is not installed at this point; move the vetted lines below the step that installs it" >&2; exit 1; } && \
    if /usr/bin/python3 -m pip --version >/dev/null 2>&1; then PIP_BREAK_SYSTEM_PACKAGES=1 /usr/bin/python3 -m pip install --no-cache-dir --no-deps --require-hashes -r /vetted/requirements.lock; \
    else uv pip install --python /usr/bin/python3 --break-system-packages --no-deps --require-hashes -r /vetted/requirements.lock; fi && \
    sed -nE 's/^([A-Za-z0-9_.-]+==[^ ;\\]+).*/\1/p' /vetted/requirements.lock > /vetted/constraints.txt
ENV PIP_CONSTRAINT=/vetted/constraints.txt UV_CONSTRAINT=/vetted/constraints.txt
RUN python3 -m pip install --user --no-cache-dir \
    "runpod~=1.7" \
    "aiohttp~=3.11"

USER root

COPY handler.py /handler.py
COPY src /src

# Sensible defaults; all overridable from the endpoint template.
# NO_COLOR/TQDM_DISABLE keep ANSI color codes and progress-bar redraws out of
# captured worker logs.
ENV GPU_MEMORY_UTILIZATION="0.90" \
    RAW_OPENAI_OUTPUT="true" \
    MAX_CONCURRENCY="30" \
    SERVER_STARTUP_TIMEOUT="1200" \
    NO_COLOR="1" \
    TQDM_DISABLE="1"

USER runner

CMD ["python3", "-u", "/handler.py"]
