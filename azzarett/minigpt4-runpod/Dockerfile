FROM runpod/pytorch:2.0.1-py3.10-cuda11.8.0-devel@sha256:c1e7c6ff4a4e4d164c62d00b96ab3b1e0b81d0d851e6a417bbdd8cb245a129fd
RUN { [ -s /etc/ssl/certs/ca-certificates.crt ] || ! command -v apt-get >/dev/null || { apt-get update && apt-get install -y --no-install-recommends ca-certificates && rm -rf /var/lib/apt/lists/*; }; } && for f in /etc/apt/sources.list /etc/apt/sources.list.d/ubuntu.sources /etc/apt/sources.list.d/debian.sources; do [ ! -f "$f" ] || sed -i -E 's#https?://(archive|security)\.ubuntu\.com/ubuntu/?#http://snapshot.ubuntu.com/ubuntu/20261211T173500Z/#; s#https?://(deb|security)\.debian\.org/debian-security/?#http://snapshot.debian.org/archive/debian-security/20261211T173500Z/#; s#https?://deb\.debian\.org/debian/?#http://snapshot.debian.org/archive/debian/20261211T173500Z/#' "$f"; done && { [ ! -d /etc/apt/apt.conf.d ] || echo 'Acquire::Check-Valid-Until "false";' > /etc/apt/apt.conf.d/99vetted-snapshot; }

# Install system dependencies
RUN apt-get update && apt-get install -y \
    libgl1 libglib2.0-0 poppler-utils tesseract-ocr git wget build-essential python3-dev cmake && \
    rm -rf /var/lib/apt/lists/*

# Set library path for bitsandbytes
# ENV LD_LIBRARY_PATH="/usr/local/cuda/lib64:/opt/conda/lib:$LD_LIBRARY_PATH"

WORKDIR /app

# Copy and install Python dependencies
COPY requirements.txt .
COPY requirements.lock /vetted/requirements.lock
RUN [ -x /usr/bin/python ] || { echo "vetted: /usr/bin/python is not installed at this point; move the vetted lines below the step that installs it" >&2; exit 1; } && \
    if /usr/bin/python -m pip --version >/dev/null 2>&1; then PIP_BREAK_SYSTEM_PACKAGES=1 /usr/bin/python -m pip install --no-cache-dir --no-deps --require-hashes -r /vetted/requirements.lock; \
    else uv pip install --python /usr/bin/python --break-system-packages --no-deps --require-hashes -r /vetted/requirements.lock; fi && \
    sed -nE 's/^([A-Za-z0-9_.-]+==[^ ;\\]+).*/\1/p' /vetted/requirements.lock > /vetted/constraints.txt
ENV PIP_CONSTRAINT=/vetted/constraints.txt UV_CONSTRAINT=/vetted/constraints.txt
RUN pip install --no-cache-dir torch==2.8.0 torchvision==0.23.0 torchaudio==2.8.0
RUN pip install --upgrade pip && pip install -r requirements.txt

# Copy the rest of the application
COPY . .

# Create volume directory structure
RUN mkdir -p /runpod-volume/cache /runpod-volume/checkpoints

# Set environment variables for cache
ENV HF_HOME="/runpod-volume/cache"
ENV HF_HUB_CACHE="/runpod-volume/cache/hub"
ENV TRANSFORMERS_CACHE="/runpod-volume/cache/transformers"

# Model will be auto-downloaded on first run if not present
# To pre-download during build (optional, adds ~13GB to image):
# RUN mkdir -p checkpoints/mini-gpt4-7b && \
#     cd checkpoints/mini-gpt4-7b && \
#     wget https://huggingface.co/Vision-CAIR/MiniGPT-4/resolve/main/model.pth -O model.pth

# Set the entrypoint
CMD [ "python", "-u", "handler.py" ]
