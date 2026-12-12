FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg git \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# torch cu128: sm_80 through sm_120 (Blackwell) — the whole Runpod fleet works
RUN pip install --no-cache-dir torch==2.9.1 torchaudio==2.9.1 \
    --index-url https://download.pytorch.org/whl/cu128

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Bake model weights into the image (download only — no load at build time)
RUN python -c "from huggingface_hub import snapshot_download; snapshot_download('Qwen/Qwen3-TTS-12Hz-1.7B-Base'); snapshot_download('Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign')"

CMD ["python", "-u", "handler.py"]
