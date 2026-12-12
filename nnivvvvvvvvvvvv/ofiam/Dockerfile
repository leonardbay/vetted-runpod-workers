FROM runpod/worker-comfyui:5.8.6-base-cuda12.8.1

USER root

# Only code is baked into the image. Models and private LoRAs live on the
# RunPod network volume and are never committed to GitHub.
RUN git clone --depth 1 https://github.com/rgthree/rgthree-comfy.git /comfyui/custom_nodes/rgthree-comfy \
    && git clone --depth 1 https://github.com/blue-pen5805/ComfyUI-krea2-negpip.git /comfyui/custom_nodes/ComfyUI-krea2-negpip \
    && git clone --depth 1 https://github.com/erosDiffusion/ComfyUI-EulerDiscreteScheduler.git /comfyui/custom_nodes/erosdiffusion-eulerflowmatchingdiscretescheduler \
    && git clone --depth 1 https://github.com/harukimix/KreaSeedVarianceEnhancer.git /comfyui/custom_nodes/KreaSeedVarianceEnhancer \
    && git clone --depth 1 https://github.com/Suzie1/ComfyUI_Comfyroll_CustomNodes.git /comfyui/custom_nodes/ComfyUI_Comfyroll_CustomNodes \
    && for req in /comfyui/custom_nodes/*/requirements.txt; do [ -f "$req" ] && uv pip install -r "$req" || true; done \
    && uv pip install "transformers>=4.50.3,<5" "huggingface-hub<1.0"

COPY workflows /opt/ofmia/workflows
COPY asset_manifest.json /opt/ofmia/asset_manifest.json
COPY validate_assets.py /opt/ofmia/validate_assets.py
COPY start-ofmia.sh /start-ofmia.sh
RUN chmod +x /start-ofmia.sh

ENV OFMIA_STRICT_ASSETS=false
CMD ["/start-ofmia.sh"]
