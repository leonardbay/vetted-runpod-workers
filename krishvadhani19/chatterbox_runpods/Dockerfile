FROM runpod/base:0.6.3-cuda12.1.0@sha256:99e41b27f77f0a6d1c0f14553d45f24fb2006dae2eaa7484416924204d2f2b0b  
  
# Set python3.11 as the default python (matches Chatterbox's tested environment)  
RUN ln -sf $(which python3.11) /usr/local/bin/python && \  
    ln -sf $(which python3.11) /usr/local/bin/python3  
  
# Install packages directly from PyPI  
COPY requirements.lock /vetted/requirements.lock
RUN [ -x /usr/local/bin/python ] || { echo "vetted: /usr/local/bin/python is not installed at this point; move the vetted lines below the step that installs it" >&2; exit 1; } && \
    if /usr/local/bin/python -m pip --version >/dev/null 2>&1; then PIP_BREAK_SYSTEM_PACKAGES=1 /usr/local/bin/python -m pip install --no-cache-dir --no-deps --require-hashes -r /vetted/requirements.lock; \
    else uv pip install --python /usr/local/bin/python --break-system-packages --no-deps --require-hashes --no-config --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match -r /vetted/requirements.lock; fi && \
    sed -nE 's/^([A-Za-z0-9_.-]+==[^ ;\\]+).*/\1/p' /vetted/requirements.lock > /vetted/constraints.txt
ENV PIP_CONSTRAINT=/vetted/constraints.txt UV_CONSTRAINT=/vetted/constraints.txt
RUN python -m pip install --upgrade pip && \  
    python -m pip install torch==2.7.1 torchaudio==2.7.1 --index-url https://download.pytorch.org/whl/cu128 && \
    python -m pip install --no-deps chatterbox-tts && \
    python -c "import importlib.metadata as m; print('\n'.join(r for r in m.requires('chatterbox-tts') if not r.startswith(('torch=', 'torch>', 'torchaudio'))))" > /tmp/chatterbox-deps.txt && \
    python -m pip install -r /tmp/chatterbox-deps.txt runpod hf-transfer
  
# Set environment variables for optimized Hugging Face downloads
ENV HF_HUB_ENABLE_HF_TRANSFER=1

# Add handler  
ADD handler.py .  
  
# Run the handler  
CMD python -u /handler.py