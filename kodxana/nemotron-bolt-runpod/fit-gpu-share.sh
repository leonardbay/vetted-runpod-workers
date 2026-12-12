#!/bin/sh
if [ -n "$LANGPU_VRAM_MIB" ]; then
  card=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits -i 0 | head -1)
  share=${GPU_MEMORY_UTILIZATION:-0.9}
  GPU_MEMORY_UTILIZATION=$(awk -v s="$share" -v p="$LANGPU_VRAM_MIB" -v c="$card" 'BEGIN { f = s * p / c; if (f > s) f = s; printf "%.4f", f }')
  export GPU_MEMORY_UTILIZATION
  echo "GPU_MEMORY_UTILIZATION $GPU_MEMORY_UTILIZATION: $share of the $LANGPU_VRAM_MIB MiB pool on a $card MiB card"
fi
exec /opt/queue/bin/python /src/main.py "$@"
