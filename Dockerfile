# TokenSpeed serverless worker for Runpod
# Base image: official TokenSpeed release (Ubuntu 24.04, CUDA 13.0, torch 2.13)
FROM lightseekorg/tokenspeed:0.1.0

USER root
WORKDIR /

# Local weights cache used when no network volume is attached.
RUN mkdir -p /models && chown runner:runner /models

# Install as the runner user into ~/.local (like the base image installs
# TokenSpeed) so pip never tries to uninstall Debian-managed system packages
# (e.g. cryptography, which has no RECORD file and hard-fails the build).
USER runner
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
