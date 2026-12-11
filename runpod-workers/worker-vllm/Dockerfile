# Worker image = official vLLM OpenAI server image + RunPod serverless wrapper.
# vLLM upgrades are now a single build ARG:
#   docker buildx build --build-arg VLLM_VERSION=v0.23.0 ...
ARG VLLM_VERSION=v0.34.0
FROM vllm/vllm-openai:v0.34.0@sha256:20fdb089454afbb324efa4110a2c025ff7b27cc1a086e07aa580b18df8ad1ce1
# Re-declare so the stage can reference it in RUN steps below.
ARG VLLM_VERSION

# RunPod serverless SDK + HTTP proxy deps (vLLM itself comes from the base image).
COPY builder/requirements.txt /requirements.txt
COPY requirements.lock /vetted/requirements.lock
RUN [ -x /usr/bin/python3 ] || { echo "vetted: /usr/bin/python3 is not installed at this point; move the vetted lines below the step that installs it" >&2; exit 1; } && \
    if /usr/bin/python3 -m pip --version >/dev/null 2>&1; then PIP_BREAK_SYSTEM_PACKAGES=1 /usr/bin/python3 -m pip install --no-cache-dir --no-deps --require-hashes -r /vetted/requirements.lock; \
    else uv pip install --python /usr/bin/python3 --break-system-packages --no-deps --require-hashes --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match -r /vetted/requirements.lock; fi && \
    sed -nE 's/^([A-Za-z0-9_.-]+==[^ ;\\]+).*/\1/p' /vetted/requirements.lock > /vetted/constraints.txt
ENV PIP_CONSTRAINT=/vetted/constraints.txt UV_CONSTRAINT=/vetted/constraints.txt
RUN python3 -m ensurepip --upgrade 2>/dev/null || true \
    && python3 -m pip install --no-cache-dir -r /requirements.txt

# bitsandbytes moved out of vLLM core into the out-of-tree vllm-bnb-plugin in
# v0.28.0 (vllm-project/vllm#43529). The --no-deps is load-bearing: the plugin
# declares an UNPINNED `vllm` dependency, and letting pip resolve it replaces
# the base image's vLLM — it once backtracked to vllm 0.19.1, producing an
# image tagged v0.28.0 that actually contained 0.19.1 (broken deep_ep/NCCL
# mix). Its only real runtime need is the `bitsandbytes` package, pinned in
# builder/requirements.txt.
RUN python3 -m pip install --no-cache-dir --no-deps "vllm-bnb-plugin>=0.0.3"

# Guard rail: the base image's vLLM must survive our pip installs — fail the
# build loudly if the installed version no longer matches the requested tag.
RUN test "$(python3 -c 'import vllm; print(vllm.__version__)')" = "${VLLM_VERSION#v}"

# Setup for Option 2: building the image with the model baked in.
ARG MODEL_NAME=""
ARG MODEL_REVISION=""
ARG TOKENIZER_NAME=""
ARG TOKENIZER_REVISION=""
ARG QUANTIZATION=""
ARG BASE_PATH="/runpod-volume"

ENV MODEL_NAME=$MODEL_NAME \
    MODEL_REVISION=$MODEL_REVISION \
    TOKENIZER_NAME=$TOKENIZER_NAME \
    TOKENIZER_REVISION=$TOKENIZER_REVISION \
    QUANTIZATION=$QUANTIZATION \
    BASE_PATH=$BASE_PATH \
    # The RunPod network volume mounts at $BASE_PATH; keep the HF cache there so
    # model downloads persist across worker cold starts.
    HF_HOME="${BASE_PATH}/huggingface-cache/hub" \
    HUGGINGFACE_HUB_CACHE="${BASE_PATH}/huggingface-cache/hub" \
    HF_DATASETS_CACHE="${BASE_PATH}/huggingface-cache/datasets" \
    # Same for vLLM's torch.compile cache: otherwise every cold start recompiles
    # (~30 s for Qwen3-8B on an RTX 4090). With this image's torch (AOT + mega
    # artifact on by default) the cache key includes the GPU name and the
    # torch/Triton/CUDA builds, so GPU types sharing a volume get separate
    # entries. Without a volume BASE_PATH is a plain container directory, as
    # before. src/compile_cache.py falls back to vLLM's default root if the
    # volume is full or read-only.
    VLLM_CACHE_ROOT="${BASE_PATH}/vllm-cache" \
    HF_HUB_ENABLE_HF_TRANSFER=0 \
    TOKENIZERS_PARALLELISM=false

COPY src /src

# Optionally bake the model into the image at build time. Pass the
# HF_TOKEN build secret if the repo is gated:
#   docker buildx build --secret id=HF_TOKEN ... --build-arg MODEL_NAME=...
RUN --mount=type=secret,id=HF_TOKEN,required=false \
    if [ -n "$MODEL_NAME" ]; then \
        if [ -f /run/secrets/HF_TOKEN ]; then \
            export HF_TOKEN=$(cat /run/secrets/HF_TOKEN); \
        fi && \
        python3 /src/download_model.py; \
    fi

# Explicit ENTRYPOINT so the base image cannot swallow our command.
ENTRYPOINT ["python3", "/src/main.py"]
