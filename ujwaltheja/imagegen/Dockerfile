# Weights are baked in so a cold start loads from disk instead of downloading FLUX.2.
# Base tag is the current RunPod PyTorch 2.9 / CUDA 12.8 image (RTX 4090 and 5090).
FROM runpod/pytorch:1.5.1-rc.175-cu1281-torch291-ubuntu2204

WORKDIR /app

ENV HF_HOME=/opt/hf \
    HF_HUB_CACHE=/opt/hf/hub \
    PYTHONUNBUFFERED=1 \
    CAST_DIR=/cast \
    MODEL_ID=black-forest-labs/FLUX.2-klein-4B \
    WARMUP=1

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade-strategy only-if-needed -r requirements.txt \
    && python -c "import pathlib; from huggingface_hub import snapshot_download; p = snapshot_download('black-forest-labs/FLUX.2-klein-4B', revision='e7b7dc27f91deacad38e78976d1f2b499d76a294'); r = pathlib.Path(p).parents[1] / 'refs'; r.mkdir(exist_ok=True); (r / 'main').write_text('e7b7dc27f91deacad38e78976d1f2b499d76a294')"

COPY cast /cast
COPY prompt_build.py handler.py ./

# Worker must not stall on Hugging Face at request time.
ENV HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1

CMD ["python", "-u", "handler.py"]
