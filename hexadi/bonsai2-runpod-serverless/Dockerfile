# syntax=docker/dockerfile:1

ARG CUDA_VERSION=12.4.1

FROM nvidia/cuda:12.4.1-devel-ubuntu22.04@sha256:da6791294b0b04d7e65d87b7451d6f2390b4d36225ab0701ee7dfec5769829f5 AS builder
RUN for f in /etc/apt/sources.list /etc/apt/sources.list.d/ubuntu.sources /etc/apt/sources.list.d/debian.sources; do [ ! -f "$f" ] || sed -i -E 's#https?://(archive|security)\.ubuntu\.com/ubuntu/?#http://snapshot.ubuntu.com/ubuntu/20261211T161600Z/#; s#https?://(deb|security)\.debian\.org/debian-security/?#http://snapshot.debian.org/archive/debian-security/20261211T161600Z/#; s#https?://deb\.debian\.org/debian/?#http://snapshot.debian.org/archive/debian/20261211T161600Z/#' "$f"; done && { [ ! -d /etc/apt/apt.conf.d ] || echo 'Acquire::Check-Valid-Until "false";' > /etc/apt/apt.conf.d/99vetted-snapshot; }

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    ca-certificates \
    cmake \
    git \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /src

# Bonsai 2 PQ2_0/PTQ1_0 requires the PrismML llama.cpp fork.
RUN git init -q llama.cpp && cd llama.cpp && \
    git fetch -q --depth 1 https://github.com/PrismML-Eng/llama.cpp.git b5cf8ce02aaf95c15375e2ed97f273fa7e274f5c && \
    git checkout -q FETCH_HEAD

WORKDIR /src/llama.cpp

# Docker builds do not have a real NVIDIA driver mounted. CUDA devel images
# provide libcuda.so as a stub specifically for link-time use. Some linkers
# resolve the transitive SONAME as libcuda.so.1, so provide that alias too.
RUN test -f /usr/local/cuda/lib64/stubs/libcuda.so \
    && ln -sf libcuda.so /usr/local/cuda/lib64/stubs/libcuda.so.1

ENV LIBRARY_PATH=/usr/local/cuda/lib64/stubs
ENV LD_LIBRARY_PATH=/usr/local/cuda/lib64/stubs

# Build for the 24 GB Ampere/Ada GPUs exposed by the Hub presets:
# sm_86 = RTX 3090/A5000, sm_89 = RTX 4090/L4.
RUN cmake -S . -B build \
      -DGGML_CUDA=ON \
      -DGGML_NATIVE=OFF \
      -DLLAMA_CURL=OFF \
      -DCMAKE_BUILD_TYPE=Release \
      -DCMAKE_CUDA_ARCHITECTURES="86;89" \
      -DCMAKE_EXE_LINKER_FLAGS="-L/usr/local/cuda/lib64/stubs -Wl,-rpath-link,/usr/local/cuda/lib64/stubs" \
      -DCMAKE_SHARED_LINKER_FLAGS="-L/usr/local/cuda/lib64/stubs -Wl,-rpath-link,/usr/local/cuda/lib64/stubs" \
    && cmake --build build --config Release -j"$(nproc)" --target llama-server

FROM nvidia/cuda:12.4.1-runtime-ubuntu22.04@sha256:517da2300c184c9999ec203c2665244bdebd3578d12fcc7065e83667932643d9
RUN for f in /etc/apt/sources.list /etc/apt/sources.list.d/ubuntu.sources /etc/apt/sources.list.d/debian.sources; do [ ! -f "$f" ] || sed -i -E 's#https?://(archive|security)\.ubuntu\.com/ubuntu/?#http://snapshot.ubuntu.com/ubuntu/20261211T161600Z/#; s#https?://(deb|security)\.debian\.org/debian-security/?#http://snapshot.debian.org/archive/debian-security/20261211T161600Z/#; s#https?://deb\.debian\.org/debian/?#http://snapshot.debian.org/archive/debian/20261211T161600Z/#' "$f"; done && { [ ! -d /etc/apt/apt.conf.d ] || echo 'Acquire::Check-Valid-Until "false";' > /etc/apt/apt.conf.d/99vetted-snapshot; }

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    MODEL_REPO=prism-ml/Ternary-Bonsai-2-27B-gguf \
    MODEL_FILE=Ternary-Bonsai-2-27B-PTQ1_0.gguf \
    CONTEXT_SIZE=32768 \
    GPU_LAYERS=99 \
    PARALLEL=1 \
    DEFAULT_MAX_TOKENS=16384 \
    DEFAULT_REASONING_EFFORT=medium

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    libgomp1 \
    python3 \
    python3-pip \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Runtime libcuda.so.1 comes from the NVIDIA driver mounted by RunPod.
COPY --from=builder /src/llama.cpp/build/bin/ /opt/prism/bin/
COPY requirements.txt /app/requirements.txt
RUN python3 -m pip install --no-cache-dir -r /app/requirements.txt

COPY start_bonsai.sh /app/start_bonsai.sh
COPY handler.py /app/handler.py
RUN chmod +x /app/start_bonsai.sh && mkdir -p /models

CMD ["python3", "-u", "/app/handler.py"]
