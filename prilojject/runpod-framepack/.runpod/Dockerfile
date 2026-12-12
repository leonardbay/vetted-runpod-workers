# Runpod Hub always builds from a Dockerfile. This thin file lets the Hub
# reuse the already-built public image instead of compiling the worker again.
# The real build recipe lives in the repository-root Dockerfile.
#
# Pin the digest (not a floating :latest). Releases of this repo must still
# use targetCommitish=main — this digest is the image pin, not the git target.
#
# Base: :v1.0.0 (Docker-v2 manifest of the Coder 3 smoke-tested image; config
# sha256:8a6799a5275de12819079fa5f3a3910b073bc61a1edb8a860a3ceb53e1281801).
FROM ghcr.io/prilojject/runpod-framepack@sha256:587f1a14759e6140329305f261584c2253752ab960d258739e96a6519b931b02

# v1.0.1 — Blackwell support.
# The base image ships torch 2.6.0+cu126, which has kernels only up to sm_90.
# The Hub test (v1.0.0) landed on a Blackwell fallback GPU and failed with
# "CUDA error: no kernel image is available for execution on the device".
# Swap in torch 2.7.1+cu128 (kernels for sm_75..sm_90, sm_100 and sm_120).
# diffusers==0.33.1 / transformers==4.46.2 / accelerate==1.6.0 stay as they are.
# No compiled torch extension is installed (no flash-attn / sageattention /
# xformers); FramePack falls back to PyTorch SDPA, so nothing else needs a rebuild.
# The build fails here if the new torch lacks sm_120 or if any pin moved.
COPY requirements.lock /vetted/requirements.lock
RUN [ -x /opt/venv/bin/python ] || { echo "vetted: /opt/venv/bin/python is not installed at this point; move the vetted lines below the step that installs it" >&2; exit 1; } && \
    if /opt/venv/bin/python -m pip --version >/dev/null 2>&1; then PIP_BREAK_SYSTEM_PACKAGES=1 /opt/venv/bin/python -m pip install --no-cache-dir --no-deps --require-hashes -r /vetted/requirements.lock; \
    else uv pip install --python /opt/venv/bin/python --break-system-packages --no-deps --require-hashes --no-config --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match -r /vetted/requirements.lock; fi && \
    sed -nE 's/^([A-Za-z0-9_.-]+==[^ ;\\]+).*/\1/p' /vetted/requirements.lock > /vetted/constraints.txt
ENV PIP_CONSTRAINT=/vetted/constraints.txt UV_CONSTRAINT=/vetted/constraints.txt
COPY src/models.py /app/src/models.py
RUN python -m pip install --no-cache-dir \
        torch==2.7.1 torchvision==0.22.1 torchaudio==2.7.1 \
        --index-url https://download.pytorch.org/whl/cu128 \
    && python -c "import torch, torchvision, torchaudio, diffusers, transformers, accelerate, runpod; \
flags = torch._C._cuda_getArchFlags(); print('torch', torch.__version__, '| cuda', torch.version.cuda, '| archs', flags, \
'| diffusers', diffusers.__version__, '| transformers', transformers.__version__, '| accelerate', accelerate.__version__); \
assert torch.__version__.startswith('2.7.1') and torch.version.cuda == '12.8', torch.__version__; \
assert 'sm_120' in flags and 'sm_89' in flags and 'sm_86' in flags, flags; \
assert diffusers.__version__ == '0.33.1' and transformers.__version__ == '4.46.2' and accelerate.__version__ == '1.6.0'" \
    && for m in flash_attn sageattention xformers; do python -c "import $m" 2>/dev/null && { echo "unexpected $m"; exit 1; }; done; \
    python -m pip freeze > /app/requirements.lock
