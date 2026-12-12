FROM runpod/worker-comfyui:5.8.6-base-cuda12.8.1@sha256:1d4281e01c2bf93762d2d799edb3be4d169a7f9cfdd16ce2d3a6c68dbc9fcb6f

USER root

# Only code is baked into the image. Models and private LoRAs live on the
# RunPod network volume and are never committed to GitHub.
COPY requirements.lock /vetted/requirements.lock
RUN [ -x /opt/venv/bin/python ] || { echo "vetted: /opt/venv/bin/python is not installed at this point; move the vetted lines below the step that installs it" >&2; exit 1; } && \
    if /opt/venv/bin/python -m pip --version >/dev/null 2>&1; then PIP_BREAK_SYSTEM_PACKAGES=1 /opt/venv/bin/python -m pip install --no-cache-dir --no-deps --require-hashes -r /vetted/requirements.lock; \
    else uv pip install --python /opt/venv/bin/python --break-system-packages --no-deps --require-hashes --no-config --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match -r /vetted/requirements.lock; fi && \
    sed -nE 's/^([A-Za-z0-9_.-]+==[^ ;\\]+).*/\1/p' /vetted/requirements.lock > /vetted/constraints.txt
ENV PIP_CONSTRAINT=/vetted/constraints.txt UV_CONSTRAINT=/vetted/constraints.txt
RUN set -- \
        https://github.com/rgthree/rgthree-comfy.git rgthree-comfy 35c9f1e186603ba312d3b15350e89aa50b860ee6 \
        https://github.com/blue-pen5805/ComfyUI-krea2-negpip.git ComfyUI-krea2-negpip 3740add9dbdc9f254a2befda30e95ba95e3b115d \
        https://github.com/erosDiffusion/ComfyUI-EulerDiscreteScheduler.git erosdiffusion-eulerflowmatchingdiscretescheduler eb5bd4dc43ad15becb62e387fa4d07503a4a3737 \
        https://github.com/harukimix/KreaSeedVarianceEnhancer.git KreaSeedVarianceEnhancer 1515d23a5b399a44ccd97482e1105a43937268ae \
        https://github.com/Suzie1/ComfyUI_Comfyroll_CustomNodes.git ComfyUI_Comfyroll_CustomNodes d78b780ae43fcf8c6b7c6505e6ffb4584281ceca \
    && while [ $# -gt 0 ]; do \
        git init -q "/comfyui/custom_nodes/$2" && git -C "/comfyui/custom_nodes/$2" fetch -q --depth 1 "$1" "$3" \
        && git -C "/comfyui/custom_nodes/$2" checkout -q FETCH_HEAD && shift 3; \
    done \
    && for req in /comfyui/custom_nodes/*/requirements.txt; do [ -f "$req" ] && uv pip install -r "$req" || true; done \
    && uv pip install "transformers>=4.50.3,<5" "huggingface-hub<1.0"

COPY workflows /opt/ofmia/workflows
COPY asset_manifest.json /opt/ofmia/asset_manifest.json
COPY validate_assets.py /opt/ofmia/validate_assets.py
COPY start-ofmia.sh /start-ofmia.sh
RUN chmod +x /start-ofmia.sh

ENV OFMIA_STRICT_ASSETS=false
CMD ["/start-ofmia.sh"]
