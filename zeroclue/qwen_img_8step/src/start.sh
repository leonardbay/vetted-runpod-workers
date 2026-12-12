#!/usr/bin/env bash

echo "worker-comfyui: Build version ${BUILD_VERSION:-unknown}"

# SYMLINK MODEL DIRS TO NETWORK VOLUME IF PRESENT
if mountpoint -q /runpod-volume 2>/dev/null; then
    echo "worker-comfyui: Network volume detected, symlinking model dirs to /runpod-volume"
    for dir in diffusion_models clip vae loras; do
        mkdir -p "/runpod-volume/comfyui/models/$dir"
        ln -sfn "/runpod-volume/comfyui/models/$dir" "/comfyui/models/$dir"
    done
else
    echo "worker-comfyui: No network volume detected, using local model storage"
fi

# Download missing models via hf download (hf_xet chunk-based parallel transfers).
# Runs in foreground so models are guaranteed ready before ComfyUI starts.
echo "worker-comfyui: Validating models..."
/usr/local/bin/check-models.sh

# Use libtcmalloc for better memory management
TCMALLOC="$(ldconfig -p | grep -Po "libtcmalloc.so.\d" | head -n 1)"
export LD_PRELOAD="${TCMALLOC}"

# Ensure ComfyUI-Manager runs in offline network mode inside the container
comfy-manager-set-mode offline || echo "worker-comfyui - Could not set ComfyUI-Manager network_mode" >&2

echo "worker-comfyui: Starting ComfyUI"

# Allow operators to tweak verbosity; default is DEBUG.
: "${COMFY_LOG_LEVEL:=DEBUG}"

COMFY_POOL_ARGS=()
if [ -n "${LANGPU_VRAM_MIB:-}" ]; then
    card_mib="$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits -i 0 2>/dev/null | head -1 || true)"
    case "${card_mib}" in
        "" | *[!0-9]*) echo "worker-comfyui: could not read the GPU's memory, not fitting ComfyUI to the lanGPU pool" ;;
        *)
            if [ "${card_mib}" -gt "${LANGPU_VRAM_MIB}" ]; then
                reserve_gb="$(awk -v c="${card_mib}" -v p="${LANGPU_VRAM_MIB}" 'BEGIN { printf "%.1f", (c - p) / 1024 + 3 }')"
                echo "worker-comfyui: lanGPU pool ${LANGPU_VRAM_MIB} MiB on a ${card_mib} MiB GPU: --reserve-vram ${reserve_gb}"
                COMFY_POOL_ARGS=(--reserve-vram "${reserve_gb}")
            fi
            ;;
    esac
fi

# Serve the API and don't shutdown the container
if [ "$SERVE_API_LOCALLY" == "true" ]; then
    python -u /comfyui/main.py --disable-auto-launch --disable-metadata --listen --verbose "${COMFY_LOG_LEVEL}" --log-stdout "${COMFY_POOL_ARGS[@]}" &
    echo $! > /tmp/comfyui.pid

    echo "worker-comfyui: Starting RunPod Handler"
    python -u /handler.py --rp_serve_api --rp_api_host=0.0.0.0
else
    python -u /comfyui/main.py --disable-auto-launch --disable-metadata --verbose "${COMFY_LOG_LEVEL}" --log-stdout "${COMFY_POOL_ARGS[@]}" &
    echo $! > /tmp/comfyui.pid

    echo "worker-comfyui: Starting RunPod Handler"
    python -u /handler.py
fi
