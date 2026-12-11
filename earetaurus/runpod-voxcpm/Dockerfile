FROM python:3.11-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.14@sha256:c27ad011934a5ce853963fef628d402706dac38f6621bf9ccdae416e8fb225e8 /uv /uvx /bin/
WORKDIR /app
COPY requirements.txt .
COPY handler.py .
COPY qtest_predownload.py .
COPY .runpod /app/.runpod
RUN apt update && apt install build-essential -y --no-install-recommends && rm -rf /var/lib/apt/lists/*
RUN uv pip install --no-cache-dir -r requirements.txt --system
ENV HF_HOME=/workspace/hf
ENV VOXCPM_MODEL=openbmb/VoxCPM-0.5B
ENV TOKENIZERS_PARALLELISM=false
ENV retry_badcase=false
RUN uv run qtest_predownload.py
#CMD ["python3", "-u", "handler.py"]
CMD ["uv", "run", "handler.py"]