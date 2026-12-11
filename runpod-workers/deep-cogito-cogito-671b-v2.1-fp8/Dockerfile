FROM runpod/worker-v1-vllm:v2.11.0@sha256:073d411568c542222e9b633a2b8f3f409a8a5835e497ea8f0be11204fc17fed7
COPY requirements.lock /vetted/requirements.lock
RUN [ -x /usr/bin/python3 ] || { echo "vetted: /usr/bin/python3 is not installed at this point; move the vetted lines below the step that installs it" >&2; exit 1; } && \
    if /usr/bin/python3 -m pip --version >/dev/null 2>&1; then PIP_BREAK_SYSTEM_PACKAGES=1 /usr/bin/python3 -m pip install --no-cache-dir --no-deps --require-hashes -r /vetted/requirements.lock; \
    else uv pip install --python /usr/bin/python3 --break-system-packages --no-deps --require-hashes --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match -r /vetted/requirements.lock; fi && \
    sed -nE 's/^([A-Za-z0-9_.-]+==[^ ;\\]+).*/\1/p' /vetted/requirements.lock > /vetted/constraints.txt
ENV PIP_CONSTRAINT=/vetted/constraints.txt UV_CONSTRAINT=/vetted/constraints.txt
RUN pip install vllm>=0.11.0
# Setup environment variables
ARG MODEL_NAME="deepcogito/cogito-671b-v2.1-FP8"
ARG TOKENIZER_NAME=""
ARG BASE_PATH="/runpod-volume"
ARG QUANTIZATION=""
ARG MODEL_REVISION="d7d7d21d228938d951ba7544f260146d3ed15f47"
ARG TOKENIZER_REVISION="d7d7d21d228938d951ba7544f260146d3ed15f47"

ENV MODEL_NAME=$MODEL_NAME \
    MODEL_REVISION=$MODEL_REVISION \
    TOKENIZER_NAME=$TOKENIZER_NAME \
    TOKENIZER_REVISION=$TOKENIZER_REVISION \
    BASE_PATH=$BASE_PATH \
    QUANTIZATION=$QUANTIZATION \
    HF_DATASETS_CACHE="${BASE_PATH}/huggingface-cache/datasets" \
    HUGGINGFACE_HUB_CACHE="${BASE_PATH}/huggingface-cache/hub" \
    HF_HOME="/runpod-volume" \
    HF_HUB_ENABLE_HF_TRANSFER=0 \
    HF_HUB_DISABLE_PROGRESS_BARS=1

# Copy application code in a separate layer - this will be rebuilt more frequently
COPY utils.py /src/utils.py
COPY handler.py /src/handler.py


CMD ["python3", "/src/handler.py"]




