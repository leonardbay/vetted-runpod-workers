# runpod-qwen21 — Qwen Image 2.1 serverless worker (CUDA 13.0)
#
# - Qwen Image 2.1 official INT8 ConvRot DiT + Qwen3-VL-8B Heretic INT8 TE +
#   bf16 VAE + detailer LoRA, loaded from the network volume (~30GB on top
#   of the shared stack; needs a 48GB GPU)
# - Missing volume files are auto-downloaded at worker boot from
#   models-manifest.txt (populate-volume.sh, VOLUME_AUTOPOPULATE=false to skip)
# - runpod serverless handler drives ComfyUI per-job (handler.py)
#
# Build (from repo root):
#   docker build -t huchukato/comfyui-runpod-serverless:qwen21 .

FROM huchukato/comfyui-base:cu130@sha256:0a1d9ee3c4697af7fa13ca10c9ccbfe332fd58cd473d37187a72b5957224dea8

# ──────────────────────────────────────────────────────────────────────────────
# Custom nodes — image-edit stack only (no VHS / TensorRT)
# ──────────────────────────────────────────────────────────────────────────────
# NODES_BUST: bump (--build-arg NODES_BUST=<n>) to re-clone the nodes when a
# custom node repo changed but this RUN's command didn't.
ARG NODES_BUST=0
ENV GIT_TERMINAL_PROMPT=0
RUN echo "nodes bust: ${NODES_BUST}" && dl() { \
    local user="$1" repo="$2" branch="${3:-main}" dir="$4"; \
    echo "Cloning $user/$repo ($branch) -> $dir"; \
    d="/opt/comfyui-baked/custom_nodes/$dir"; git init -q "$d" && git -C "$d" fetch -q --depth 1 "https://github.com/$user/$repo.git" "$branch" && git -C "$d" checkout -q FETCH_HEAD; \
  } && \
    cd /opt/comfyui-baked/custom_nodes && \
    dl rgthree rgthree-comfy bc48c6aaeca87bedbc14245d89f9bc6be37a630e rgthree-comfy && \
    dl huchukato ComfyUI-QwenVL-Mod c038bcbebf2a9213a57fcff0555c18dca85e7079 ComfyUI-QwenVL-Mod && \
    dl huchukato ComfyUI-TagForge 3fde4bd32512fc9a0db3f3ef2ec188f5338796bd ComfyUI-TagForge && \
    dl pixaroma ComfyUI-Pixaroma c1116e86a712ec53ef47a00cb11532b667e53b37 ComfyUI-Pixaroma && \
    dl kijai ComfyUI-KJNodes 2a64f592a9b27166642527dd42f759bc73431286 ComfyUI-KJNodes && \
    dl yolain ComfyUI-Easy-Use f141539dfea4e69ac742967d5380cf97d60c007d ComfyUI-Easy-Use && \
    dl ltdrdata ComfyUI-Impact-Pack 618033852f012a988344275e34322b25541979d0 ComfyUI-Impact-Pack && \
    dl ltdrdata ComfyUI-Impact-Subpack b4bf952cde06df01eb3deff27d6dc6a9fc9d464a ComfyUI-Impact-Subpack && \
    dl huchukato ComfyUI-HuggingFace a918e110d6e7fcb2d3d337f80eb563bec72d47c6 ComfyUI-HuggingFace && \
    dl lbouaraba comfyui-krea2edit 13ef60f20828949becada815d3cbc371eb5ccaab comfyui-krea2edit


# ──────────────────────────────────────────────────────────────────────────────
# Requirements + runpod serverless SDK
# ──────────────────────────────────────────────────────────────────────────────
COPY requirements.lock /vetted/requirements.lock
RUN [ -x /usr/bin/python3 ] || { echo "vetted: /usr/bin/python3 is not installed at this point; move the vetted lines below the step that installs it" >&2; exit 1; } && \
    if /usr/bin/python3 -m pip --version >/dev/null 2>&1; then PIP_BREAK_SYSTEM_PACKAGES=1 /usr/bin/python3 -m pip install --no-cache-dir --no-deps --require-hashes -r /vetted/requirements.lock; \
    else uv pip install --python /usr/bin/python3 --break-system-packages --no-deps --require-hashes --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match -r /vetted/requirements.lock; fi && \
    sed -nE 's/^([A-Za-z0-9_.-]+==[^ ;\\]+).*/\1/p' /vetted/requirements.lock > /vetted/constraints.txt
ENV PIP_CONSTRAINT=/vetted/constraints.txt UV_CONSTRAINT=/vetted/constraints.txt
RUN bash -c 'cd /opt/comfyui-baked/custom_nodes && for node_dir in */; do \
        if [ -f "$node_dir/requirements.txt" ]; then \
            echo "Installing requirements for $node_dir..." && \
            pip install --no-cache-dir -r "$node_dir/requirements.txt" || echo "Failed to install requirements for $node_dir"; \
        fi; \
    done' && \
    pip install --no-cache-dir --no-deps "transformers>=5.2.0" && \
    pip install --no-cache-dir 'runpod>=1.12,<2' requests boto3 "huggingface_hub[cli]" hf_transfer && \
    pip cache purge

# ──────────────────────────────────────────────────────────────────────────────
# Model dirs (empty — real models come from the network volume via
# extra_model_paths.yaml written by the entrypoint)
# ──────────────────────────────────────────────────────────────────────────────
RUN mkdir -p /opt/comfyui-baked/models/{vae,vae_approx,diffusion_models,unet,text_encoders,clip_projections,loras,checkpoints,LLM,clip,clip_vision,ultralytics/bbox,sams}
RUN mkdir -p /runpod-volume


# ──────────────────────────────────────────────────────────────────────────────
# Serverless entrypoint + handler + workflow templates (API format)
# ──────────────────────────────────────────────────────────────────────────────
COPY handler.py /opt/serverless/handler.py
COPY serverless-entrypoint.sh /opt/serverless/entrypoint.sh
COPY populate-volume.sh /opt/serverless/populate-volume.sh
COPY models-manifest.txt /opt/serverless/models-manifest.txt
COPY models-deprecated.txt /opt/serverless/models-deprecated.txt
RUN chmod +x /opt/serverless/entrypoint.sh /opt/serverless/populate-volume.sh

ENV COMFYUI_DIR="/workspace/runpod-slim/ComfyUI" \
    WORKFLOWS_DIR="/opt/workflows" \
    FORGEHUB_BRANCH="1e00a25e218b9ace71b0246895edaabbfe990fb3" \
    JOB_TIMEOUT_S="1800" \
    VENV_SUFFIX="cu130"

# Base image carries ENTRYPOINT ["/start.sh"] (pod mode) — a bare CMD would be
# passed to it as args and the runpod handler would never start. Override the
# entrypoint so the container runs the serverless handler directly.
ENTRYPOINT ["/opt/serverless/entrypoint.sh"]
