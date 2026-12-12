# runpod-minimax-h3 — MiniMax H3 INT8 serverless worker (CUDA 13.0)
#
# - Comfy-Org INT8 ConvRot DiTs + Qwen3-VL-32B Heretic NVFP4 TE + lightx2v
#   turbo LoRAs, loaded from the network volume (~100GB, needs a 48GB+ GPU)
# - Missing volume files are auto-downloaded at worker boot from
#   models-manifest.txt (populate-volume.sh, VOLUME_AUTOPOPULATE=false to skip)
# - runpod serverless handler drives ComfyUI per-job (handler.py)
#

FROM huchukato/comfyui-base:cu130@sha256:0a1d9ee3c4697af7fa13ca10c9ccbfe332fd58cd473d37187a72b5957224dea8
RUN { [ -s /etc/ssl/certs/ca-certificates.crt ] || ! command -v apt-get >/dev/null || { apt-get update && apt-get install -y --no-install-recommends ca-certificates && rm -rf /var/lib/apt/lists/*; }; } && for f in /etc/apt/sources.list /etc/apt/sources.list.d/ubuntu.sources /etc/apt/sources.list.d/debian.sources; do [ ! -f "$f" ] || sed -i -E 's#https?://(archive|security)\.ubuntu\.com/ubuntu/?#http://snapshot.ubuntu.com/ubuntu/20261211T161600Z/#; s#https?://(deb|security)\.debian\.org/debian-security/?#http://snapshot.debian.org/archive/debian-security/20261211T161600Z/#; s#https?://deb\.debian\.org/debian/?#http://snapshot.debian.org/archive/debian/20261211T161600Z/#' "$f"; done && { [ ! -d /etc/apt/apt.conf.d ] || echo 'Acquire::Check-Valid-Until "false";' > /etc/apt/apt.conf.d/99vetted-snapshot; }

# ──────────────────────────────────────────────────────────────────────────────
# Custom nodes — same stack as the pod image
# ──────────────────────────────────────────────────────────────────────────────
ENV GIT_TERMINAL_PROMPT=0
RUN dl() { \
    local user="$1" repo="$2" branch="${3:-main}" dir="$4"; \
    echo "Cloning $user/$repo ($branch) -> $dir"; \
    d="/opt/comfyui-baked/custom_nodes/$dir"; git init -q "$d" && git -C "$d" fetch -q --depth 1 "https://github.com/$user/$repo.git" "$branch" && git -C "$d" checkout -q FETCH_HEAD; \
  } && \
    cd /opt/comfyui-baked/custom_nodes && \
    dl Kosinkadink ComfyUI-VideoHelperSuite 775ae691ecbab6a6d09a2c186f95d130cf8a10d3 ComfyUI-VideoHelperSuite && \
    dl yolain ComfyUI-Easy-Use f141539dfea4e69ac742967d5380cf97d60c007d ComfyUI-Easy-Use && \
    dl huchukato ComfyUI-QwenVL-Mod c038bcbebf2a9213a57fcff0555c18dca85e7079 ComfyUI-QwenVL-Mod && \
    dl huchukato ComfyUI-RIFE-TensorRT-Auto 613508ec49689b7075bccbeb39dbb816478cefd6 ComfyUI-RIFE-TensorRT-Auto && \
    dl huchukato ComfyUI-Upscaler-TensorRT-Auto 7cb04186a7e06333f49e6227f4af584a386ac9fd ComfyUI-Upscaler-TensorRT-Auto && \
    dl huchukato ComfyUI-TagForge 3fde4bd32512fc9a0db3f3ef2ec188f5338796bd ComfyUI-TagForge && \
    dl huchukato ComfyUI-PerfectVideoResolution b4f058e8ecdd1bc9b722b06893c6ce0e51639c6e ComfyUI-PerfectVideoResolution && \
    dl huchukato ComfyUI-MiniMaxH3-Director-Enhanced 45a787536f5944e2efc5d886a2eed1cd08350d3b ComfyUI-MiniMaxH3-Director-Enhanced && \
    dl pixaroma ComfyUI-Pixaroma a3d110b87bc9042a5bc16150db4987e44917c949 ComfyUI-Pixaroma && \
    dl kijai ComfyUI-KJNodes 2a64f592a9b27166642527dd42f759bc73431286 ComfyUI-KJNodes && \
    dl ltdrdata ComfyUI-Impact-Pack 246e15185ae0eb1abb2828f2095f64348da0fa1e ComfyUI-Impact-Pack && \
    dl ltdrdata ComfyUI-Impact-Subpack b4bf952cde06df01eb3deff27d6dc6a9fc9d464a ComfyUI-Impact-Subpack && \
    dl huchukato ComfyUI-HuggingFace a918e110d6e7fcb2d3d337f80eb563bec72d47c6 ComfyUI-HuggingFace


# ──────────────────────────────────────────────────────────────────────────────
# Requirements + runpod serverless SDK
# ──────────────────────────────────────────────────────────────────────────────
# libgl1/libglib2.0-0: opencv-python (VideoHelperSuite) fails to import without
# them → the whole pack never registers → missing_node_type on VHS_* nodes.
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.lock /vetted/requirements.lock
RUN [ -x /usr/bin/python3 ] || { echo "vetted: /usr/bin/python3 is not installed at this point; move the vetted lines below the step that installs it" >&2; exit 1; } && \
    if /usr/bin/python3 -m pip --version >/dev/null 2>&1; then PIP_BREAK_SYSTEM_PACKAGES=1 /usr/bin/python3 -m pip install --no-cache-dir --no-deps --require-hashes -r /vetted/requirements.lock; \
    else uv pip install --python /usr/bin/python3 --break-system-packages --no-deps --require-hashes --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match -r /vetted/requirements.lock; fi && \
    sed -nE 's/^([A-Za-z0-9_.-]+==[^ ;\\]+).*/\1/p' /vetted/requirements.lock > /vetted/constraints.txt
ENV PIP_CONSTRAINT=/vetted/constraints.txt UV_CONSTRAINT=/vetted/constraints.txt
RUN bash -c 'cd /opt/comfyui-baked/custom_nodes && for node_dir in */; do \
        if [ -f "$node_dir/requirements.txt" ]; then \
            echo "Installing requirements for $node_dir..." && \
            env -u PIP_CONSTRAINT pip install --no-cache-dir -r "$node_dir/requirements.txt" || echo "Failed to install requirements for $node_dir"; \
        fi; \
    done' && \
    pip install --no-cache-dir --no-deps "transformers>=5.2.0" && \
    pip install --no-cache-dir 'runpod>=1.12' requests boto3 "huggingface_hub[cli]" hf_transfer && \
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
    FORGEHUB_BRANCH="b366b2389a5216ab75963bcec03e14f133412116" \
    JOB_TIMEOUT_S="1800" \
    VENV_SUFFIX="cu130"

# Base image carries ENTRYPOINT ["/start.sh"] (pod mode) — a bare CMD would be
# passed to it as args and the runpod handler would never start. Override the
# entrypoint so the container runs the serverless handler directly.
ENTRYPOINT ["/opt/serverless/entrypoint.sh"]
