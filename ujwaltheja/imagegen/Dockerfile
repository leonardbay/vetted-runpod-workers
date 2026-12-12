# Weights are baked in so a cold start loads from disk instead of downloading FLUX.2.
# Base tag is the current RunPod PyTorch 2.9 / CUDA 12.8 image (RTX 4090 and 5090).
FROM runpod/pytorch:1.5.1-cu1281-torch291-ubuntu2204@sha256:eaa3123a22a3593e61801c1db9614bf35c871a5b33c06bfcab34a559ae97deea

WORKDIR /app

ENV HF_HOME=/opt/hf \
    HF_HUB_CACHE=/opt/hf/hub \
    PYTHONUNBUFFERED=1 \
    CAST_DIR=/cast \
    MODEL_ID=black-forest-labs/FLUX.2-klein-4B \
    WARMUP=1

COPY requirements.txt .
COPY requirements.lock /vetted/requirements.lock
RUN [ -x /usr/local/bin/python ] || { echo "vetted: /usr/local/bin/python is not installed at this point; move the vetted lines below the step that installs it" >&2; exit 1; } && \
    if /usr/local/bin/python -m pip --version >/dev/null 2>&1; then PIP_BREAK_SYSTEM_PACKAGES=1 /usr/local/bin/python -m pip install --no-cache-dir --no-deps --require-hashes -r /vetted/requirements.lock; \
    else uv pip install --python /usr/local/bin/python --break-system-packages --no-deps --require-hashes --no-config --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match -r /vetted/requirements.lock; fi && \
    sed -nE 's/^([A-Za-z0-9_.-]+==[^ ;\\]+).*/\1/p' /vetted/requirements.lock > /vetted/constraints.txt
ENV PIP_CONSTRAINT=/vetted/constraints.txt UV_CONSTRAINT=/vetted/constraints.txt
RUN pip install --no-cache-dir --upgrade-strategy only-if-needed -r requirements.txt \
    && python -c "import pathlib; from huggingface_hub import snapshot_download; p = snapshot_download('black-forest-labs/FLUX.2-klein-4B', revision='e7b7dc27f91deacad38e78976d1f2b499d76a294'); r = pathlib.Path(p).parents[1] / 'refs'; r.mkdir(exist_ok=True); (r / 'main').write_text('e7b7dc27f91deacad38e78976d1f2b499d76a294')"

COPY cast /cast
COPY prompt_build.py handler.py ./

# Worker must not stall on Hugging Face at request time.
ENV HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1

CMD ["python", "-u", "handler.py"]
