FROM python:3.13-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3 AS runtime
RUN for f in /etc/apt/sources.list /etc/apt/sources.list.d/ubuntu.sources; do [ ! -f "$f" ] || sed -i -E 's#https?://(archive|security)\.ubuntu\.com/ubuntu/?#http://snapshot.ubuntu.com/ubuntu/20261211T181200Z/#' "$f"; done
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app

# PyTorch's CUDA wheels bring the CUDA user-space libraries. The host supplies the driver.
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
COPY requirements.lock /vetted/requirements.lock
RUN [ -x /usr/local/bin/python ] || { echo "vetted: /usr/local/bin/python is not installed at this point; move the vetted lines below the step that installs it" >&2; exit 1; } && \
    if /usr/local/bin/python -m pip --version >/dev/null 2>&1; then PIP_BREAK_SYSTEM_PACKAGES=1 /usr/local/bin/python -m pip install --no-cache-dir --no-deps --require-hashes -r /vetted/requirements.lock; \
    else uv pip install --python /usr/local/bin/python --break-system-packages --no-deps --require-hashes -r /vetted/requirements.lock; fi && \
    sed -nE 's/^([A-Za-z0-9_.-]+==[^ ;\\]+).*/\1/p' /vetted/requirements.lock > /vetted/constraints.txt
ENV PIP_CONSTRAINT=/vetted/constraints.txt UV_CONSTRAINT=/vetted/constraints.txt
RUN python -m pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cu130 \
    torch==2.11.0 torchvision==0.26.0
COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt && python -m pip check

FROM runtime AS weights
COPY download_model.py handler.py ./
# Bake the exact upstream code and weights into the image so workers can load offline.
RUN python download_model.py

FROM runtime
ENV HF_HUB_OFFLINE=1 HF_HOME=/tmp/clipstral-hf RUNPOD_LOG_LEVEL=INFO
COPY --from=weights /opt/model /opt/model
COPY handler.py .
CMD ["python", "-u", "handler.py"]
