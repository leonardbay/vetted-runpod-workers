"""RunPod Hub source marker for the inherited ComfyUI handler.

The executable handler is supplied and maintained by the official
``runpod/worker-comfyui`` base image.  OFMIA deliberately keeps that tested
implementation instead of replacing it with a divergent copy.
"""

HANDLER_IMPLEMENTATION = "runpod/worker-comfyui:5.8.6-base-cuda12.8.1"
