FROM runpod/pytorch:2.4.0-py3.11-cuda12.4.1-devel-ubuntu22.04@sha256:61a4aafb0094cd773f11eefa378929d5a687bd775febeb78eac62fc824141fb5
RUN for f in /etc/apt/sources.list /etc/apt/sources.list.d/ubuntu.sources; do [ ! -f "$f" ] || sed -i -E 's#https?://(archive|security)\.ubuntu\.com/ubuntu/?#http://snapshot.ubuntu.com/ubuntu/20261211T174400Z/#' "$f"; done

RUN apt-get update && apt-get install -y --no-install-recommends git \
 && rm -rf /var/lib/apt/lists/*

COPY requirements.lock /vetted/requirements.lock
RUN [ -x /usr/bin/python ] || { echo "vetted: /usr/bin/python is not installed at this point; move the vetted lines below the step that installs it" >&2; exit 1; } && \
    if /usr/bin/python -m pip --version >/dev/null 2>&1; then PIP_BREAK_SYSTEM_PACKAGES=1 /usr/bin/python -m pip install --no-cache-dir --no-deps --require-hashes -r /vetted/requirements.lock; \
    else uv pip install --python /usr/bin/python --break-system-packages --no-deps --require-hashes -r /vetted/requirements.lock; fi && \
    sed -nE 's/^([A-Za-z0-9_.-]+==[^ ;\\]+).*/\1/p' /vetted/requirements.lock > /vetted/constraints.txt
ENV PIP_CONSTRAINT=/vetted/constraints.txt UV_CONSTRAINT=/vetted/constraints.txt
RUN pip install --no-cache-dir torch==2.8.0 torchvision==0.23.0 torchaudio==2.8.0

RUN pip install --no-cache-dir \
    git+https://github.com/huggingface/transformers.git@228fb4590c2bb124b01671631881fe1e2b120884 \
    git+https://github.com/zai-org/glm-ocr.git@0288f96bb9e78cb439883eaa725eeae90bd177c5 \
    runpod requests pillow accelerate

# Pre-download model weights so cold starts don't hit HuggingFace
ENV HF_HOME=/root/.cache/huggingface
RUN python3 -c "from huggingface_hub import snapshot_download; snapshot_download('zai-org/GLM-OCR', revision='2e85a62840ccac27daa451df36c736c4636b8628')"
ENV HF_HUB_OFFLINE=1

ENV MAX_IMAGE_SIDE=768
ENV MAX_NEW_TOKENS=100

COPY handler.py /handler.py

CMD ["python3", "-u", "/handler.py"]
