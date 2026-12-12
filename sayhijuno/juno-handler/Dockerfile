# Use specific version of nvidia cuda image
FROM runpod/pytorch:1.0.2-cu1281-torch280-ubuntu2404@sha256:0a360022e8de4375af99430f84e8b38951acc397252163a37ceac7204d01be35

# Labeling for GHCR, then we'll build the image :)
LABEL org.opencontainers.image.source=https://github.com/dejaydev/juno-handler
LABEL org.opencontainers.image.description="The Juno Runpod handler, my ideal vLLM worker and Dockerfile for building a beautiful image."
LABEL org.opencontainers.image.licenses=MIT

# Pick a folder, call it whatever you want - we call this project Juno.
WORKDIR /opt/juno

# NOTICE: This variable will cause uv sync to uninstall system dependencies that are not in the pyproject.toml file.
# This includes Jupyter, which is installed by default in the base image. 
# You can avoid this by unsetting UV_PROJECT_ENVIRONMENT for a venv or switching to pip to manage system packages.
ENV UV_PROJECT_ENVIRONMENT=/usr/local

COPY pyproject.toml uv.lock ./

COPY requirements.lock /vetted/requirements.lock
RUN [ -x /usr/local/bin/python ] || { echo "vetted: /usr/local/bin/python is not installed at this point; move the vetted lines below the step that installs it" >&2; exit 1; } && \
    if /usr/local/bin/python -m pip --version >/dev/null 2>&1; then PIP_BREAK_SYSTEM_PACKAGES=1 /usr/local/bin/python -m pip install --no-cache-dir --no-deps --require-hashes -r /vetted/requirements.lock; \
    else uv pip install --python /usr/local/bin/python --break-system-packages --no-deps --require-hashes --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match -r /vetted/requirements.lock; fi && \
    sed -nE 's/^([A-Za-z0-9_.-]+==[^ ;\\]+).*/\1/p' /vetted/requirements.lock > /vetted/constraints.txt
ENV PIP_CONSTRAINT=/vetted/constraints.txt UV_CONSTRAINT=/vetted/constraints.txt
RUN uv sync --no-dev

COPY juno ./juno
CMD ["python", "-m", "juno.handler", "--rp_serve_api", "--rp_api_host", "0.0.0.0"]
