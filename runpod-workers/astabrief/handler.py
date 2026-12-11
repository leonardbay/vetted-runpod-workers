"""Runpod Serverless handler for this worker.

Serving is worker-vllm's: the base image ships its handler at /src (runpod-workers/
worker-vllm, src/main.py and src/handler.py). This file runs that entrypoint unchanged,
so the model, quantization and limits come only from the environment in the Dockerfile
and the endpoint's settings.
"""
import os
import runpy
import sys


def fit_gpu_share_to_pool():
    pool_mib = os.environ.get("LANGPU_VRAM_MIB")
    if not pool_mib:
        return
    import pynvml
    pynvml.nvmlInit()
    try:
        card_mib = pynvml.nvmlDeviceGetMemoryInfo(pynvml.nvmlDeviceGetHandleByIndex(0)).total / 2**20
    finally:
        pynvml.nvmlShutdown()
    share = float(os.environ.get("GPU_MEMORY_UTILIZATION") or 0.9)
    os.environ["GPU_MEMORY_UTILIZATION"] = "%.4f" % min(share, share * int(pool_mib) / card_mib)
    print("GPU_MEMORY_UTILIZATION %s: %.0f%% of the %s MiB pool on a %.0f MiB card" % (
        os.environ["GPU_MEMORY_UTILIZATION"], share * 100, pool_mib, card_mib), flush=True)


fit_gpu_share_to_pool()
sys.path.insert(0, "/src")
runpy.run_path("/src/main.py", run_name="__main__")
