FROM nvidia/cuda:12.1.1-devel-ubuntu22.04@sha256:7012e535a47883527d402da998384c30b936140c05e2537158c80b8143ee7425
RUN for f in /etc/apt/sources.list /etc/apt/sources.list.d/ubuntu.sources /etc/apt/sources.list.d/debian.sources; do [ ! -f "$f" ] || sed -i -E 's#https?://(archive|security)\.ubuntu\.com/ubuntu/?#http://snapshot.ubuntu.com/ubuntu/20261211T161600Z/#; s#https?://(deb|security)\.debian\.org/debian-security/?#http://snapshot.debian.org/archive/debian-security/20261211T161600Z/#; s#https?://deb\.debian\.org/debian/?#http://snapshot.debian.org/archive/debian/20261211T161600Z/#' "$f"; done && { [ ! -d /etc/apt/apt.conf.d ] || echo 'Acquire::Check-Valid-Until "false";' > /etc/apt/apt.conf.d/99vetted-snapshot; }

# Install system dependencies including CUDA development tools
RUN apt-get update -y \
    && apt-get install -y python3-pip python3-dev git build-essential \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# Set up CUDA compatibility and development environment
RUN ldconfig /usr/local/cuda-12.1/compat/

# Set working directory
WORKDIR /app

# Configure CUDA path for builds that require it
ENV CUDA_HOME=/usr/local/cuda-12.1
ENV PATH=${CUDA_HOME}/bin:${PATH}
ENV LD_LIBRARY_PATH=${CUDA_HOME}/lib64:${LD_LIBRARY_PATH}
ENV PIP_ROOT_USER_ACTION=ignore
ENV PIP_PREFER_BINARY=1

# Install Python dependencies first (for better caching)
COPY builder/requirements-core.txt /app/builder/requirements-core.txt
COPY builder/requirements.txt /app/builder/requirements.txt
COPY builder/requirements-optional.txt /app/builder/requirements-optional.txt

# Install core dependencies first
COPY requirements.lock /vetted/requirements.lock
RUN [ -x /usr/bin/python3 ] || { echo "vetted: /usr/bin/python3 is not installed at this point; move the vetted lines below the step that installs it" >&2; exit 1; } && \
    if /usr/bin/python3 -m pip --version >/dev/null 2>&1; then PIP_BREAK_SYSTEM_PACKAGES=1 /usr/bin/python3 -m pip install --no-cache-dir --no-deps --require-hashes -r /vetted/requirements.lock; \
    else uv pip install --python /usr/bin/python3 --break-system-packages --no-deps --require-hashes --no-config --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match -r /vetted/requirements.lock; fi && \
    sed -nE 's/^([A-Za-z0-9_.-]+==[^ ;\\]+).*/\1/p' /vetted/requirements.lock > /vetted/constraints.txt
ENV PIP_CONSTRAINT=/vetted/constraints.txt UV_CONSTRAINT=/vetted/constraints.txt
RUN --mount=type=cache,target=/root/.cache/pip \
    python3 -m pip install --upgrade pip && \
    python3 -m pip install --upgrade -r /app/builder/requirements-core.txt

# Install main requirements
RUN --mount=type=cache,target=/root/.cache/pip \
    python3 -m pip install --no-build-isolation --upgrade -r /app/builder/requirements.txt

# Install optional requirements with CUDA support
RUN --mount=type=cache,target=/root/.cache/pip \
    CUDA_HOME=/usr/local/cuda-12.1 \
    python3 -m pip install --no-build-isolation --upgrade -r /app/builder/requirements-optional.txt || \
    echo "Optional dependencies installation completed with warnings"

# Copy project files required for installation
COPY README.md LICENSE pyproject.toml /app/
COPY nanovllm /app/nanovllm
COPY handler.py /app/handler.py

# Install nano-vllm in development mode
RUN python3 -m pip install -e .

# Set environment variables
ARG MODEL_NAME="Qwen/Qwen3-8B"
ENV MODEL_NAME=${MODEL_NAME}
ENV BASE_PATH="/runpod-volume"
ENV HF_HOME="${BASE_PATH}/huggingface-cache/hub"
ENV HF_DATASETS_CACHE="${BASE_PATH}/huggingface-cache/datasets"
ENV PYTHONPATH="/app"

# Create cache directories
RUN mkdir -p ${HF_HOME} ${HF_DATASETS_CACHE}

# Set up entry point
CMD ["python3", "/app/handler.py"]
