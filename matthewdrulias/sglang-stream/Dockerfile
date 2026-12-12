# Changed by vetted-runpod-workers: see VETTED.md in this folder for what and why.
FROM lmsysorg/sglang:v0.4.5.post2-cu124@sha256:baee0a37592ce718559b20edcdbeed2b5b09c86fb57012679783e1e0412ba03d

WORKDIR /app

# Install the StreamingLLM fork (with all deps)
COPY . /app/sglang-streamingllm
COPY requirements.lock /vetted/requirements.lock
RUN [ -x /usr/bin/python3 ] || { echo "vetted: /usr/bin/python3 is not installed at this point; move the vetted lines below the step that installs it" >&2; exit 1; } && \
    if /usr/bin/python3 -m pip --version >/dev/null 2>&1; then PIP_BREAK_SYSTEM_PACKAGES=1 /usr/bin/python3 -m pip install --no-cache-dir --no-deps --require-hashes -r /vetted/requirements.lock; \
    else uv pip install --python /usr/bin/python3 --break-system-packages --no-deps --require-hashes --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match -r /vetted/requirements.lock; fi && \
    sed -nE 's/^([A-Za-z0-9_.-]+==[^ ;\\]+).*/\1/p' /vetted/requirements.lock > /vetted/constraints.txt
ENV PIP_CONSTRAINT=/vetted/constraints.txt UV_CONSTRAINT=/vetted/constraints.txt
RUN pip install -e /app/sglang-streamingllm/python

# Install runpod
RUN pip install runpod

# Copy handler
COPY handler.py /app/handler.py

# Environment defaults
ENV MODEL_PATH="Qwen/Qwen3-8B"
ENV TP_SIZE="1"
ENV QUANTIZATION=""
ENV SINK_TOKEN_COUNT="4"
ENV CONTEXT_LENGTH="32768"
ENV HF_HOME="/runpod-volume/huggingface"

CMD ["python3", "/app/handler.py"]
