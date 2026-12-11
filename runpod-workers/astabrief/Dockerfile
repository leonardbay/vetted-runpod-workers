# Built by the Runpod Hub on each GitHub release. The image and every value
# below are the recipe Launch Builder validated; the endpoint can override any
# of them at deploy time.
FROM runpod/worker-v1-vllm:v2.27.0@sha256:fd9e5c55c996361aad2543d96d9d85ca055625ee5d1fcefa2d213141deb45e17

ENV GPU_MEMORY_UTILIZATION="0.90" \
    MAX_CONCURRENCY="30" \
    MAX_MODEL_LEN="8192" \
    MODEL_NAME="allenai/AstaBrief_8B" \
    MODEL_REVISION="6a34f54dcd7887b790a570249b4a2a2fe81c6694" \
    TOKENIZER_REVISION="6a34f54dcd7887b790a570249b4a2a2fe81c6694" \
    TENSOR_PARALLEL_SIZE="1"

COPY handler.py /handler.py

ENTRYPOINT ["python3", "/handler.py"]
