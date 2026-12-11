"""Environment-variable configuration for the TokenSpeed worker.

Every TokenSpeed server flag is driven by an environment variable so the
worker can be configured entirely from the Runpod endpoint template.
Anything not covered here can be passed verbatim via TOKENSPEED_EXTRA_ARGS.
"""

import os
import shlex

# ---------------------------------------------------------------------------
# Worker-level settings (not forwarded to `tokenspeed serve`)
# ---------------------------------------------------------------------------

SERVER_HOST = "127.0.0.1"
SERVER_PORT = int(os.getenv("TOKENSPEED_PORT", "8000"))
SERVER_URL = f"http://{SERVER_HOST}:{SERVER_PORT}"

MAX_CONCURRENCY = int(os.getenv("MAX_CONCURRENCY", "30"))
SERVER_STARTUP_TIMEOUT = int(os.getenv("SERVER_STARTUP_TIMEOUT", "1200"))
RAW_OPENAI_OUTPUT = os.getenv("RAW_OPENAI_OUTPUT", "true").lower() in ("1", "true", "yes")

MODEL_NAME = os.getenv("MODEL_NAME", "")
SERVED_MODEL_NAME = os.getenv("SERVED_MODEL_NAME") or MODEL_NAME

# Weights cache: prefer an attached network volume, fall back to container disk.
_DEFAULT_BASE_PATH = os.getenv("BASE_PATH", "/runpod-volume")
BASE_PATH = _DEFAULT_BASE_PATH if os.path.isdir(_DEFAULT_BASE_PATH) else "/models"

# ---------------------------------------------------------------------------
# Env var -> `tokenspeed serve` flag maps
# ---------------------------------------------------------------------------

# Flags that take a value. Empty env vars are skipped.
_VALUE_FLAGS = {
    "SERVED_MODEL_NAME": "--served-model-name",
    "TOKENIZER": "--tokenizer",
    "TOKENIZER_MODE": "--tokenizer-mode",
    "LOAD_FORMAT": "--load-format",
    "REVISION": "--revision",
    "HF_OVERRIDES": "--hf-overrides",
    "DTYPE": "--dtype",
    "KV_CACHE_DTYPE": "--kv-cache-dtype",
    "QUANTIZATION": "--quantization",
    "MAX_MODEL_LEN": "--max-model-len",
    "GPU_MEMORY_UTILIZATION": "--gpu-memory-utilization",
    "MAX_NUM_SEQS": "--max-num-seqs",
    "CHUNKED_PREFILL_SIZE": "--chunked-prefill-size",
    "MAX_PREFILL_TOKENS": "--max-prefill-tokens",
    "MAX_TOTAL_TOKENS": "--max-total-tokens",
    "BLOCK_SIZE": "--block-size",
    "TENSOR_PARALLEL_SIZE": "--tensor-parallel-size",
    "DATA_PARALLEL_SIZE": "--data-parallel-size",
    "EXPERT_PARALLEL_SIZE": "--expert-parallel-size",
    "ATTENTION_BACKEND": "--attention-backend",
    "MOE_BACKEND": "--moe-backend",
    "SAMPLING_BACKEND": "--sampling-backend",
    "ALL2ALL_BACKEND": "--all2all-backend",
    "REASONING_PARSER": "--reasoning-parser",
    "TOOL_CALL_PARSER": "--tool-call-parser",
    "SPECULATIVE_CONFIG": "--speculative-config",
    "SPECULATIVE_ALGORITHM": "--speculative-algorithm",
    "SPECULATIVE_DRAFT_MODEL_PATH": "--speculative-draft-model-path",
    "SPECULATIVE_NUM_STEPS": "--speculative-num-steps",
    "SPECULATIVE_NUM_DRAFT_TOKENS": "--speculative-num-draft-tokens",
    "KVSTORE_RATIO": "--kvstore-ratio",
    "CHAT_TEMPLATE": "--chat-template",
    "STREAM_INTERVAL": "--stream-interval",
    "LOG_LEVEL": "--log-level",
}

# Flags that are present/absent. Env value "true"/"1"/"yes" adds the flag.
_BOOL_FLAGS = {
    "TRUST_REMOTE_CODE": "--trust-remote-code",
    "SKIP_TOKENIZER_INIT": "--skip-tokenizer-init",
    "ENABLE_EXPERT_PARALLEL": "--enable-expert-parallel",
    "ENFORCE_EAGER": "--enforce-eager",
    "ENABLE_METRICS": "--enable-metrics",
    "ENABLE_LOG_REQUESTS": "--enable-log-requests",
    "ENABLE_CACHE_REPORT": "--enable-cache-report",
}

# Tri-state toggle: true -> --enable-prefix-caching, false -> --no-enable-prefix-caching,
# unset/empty -> engine default.
_PREFIX_CACHING_ENV = "ENABLE_PREFIX_CACHING"


def _truthy(value: str) -> bool:
    return value.strip().lower() in ("1", "true", "yes", "on")


def build_serve_command() -> list[str]:
    """Assemble the `tokenspeed serve` command from the environment."""
    if not MODEL_NAME:
        raise RuntimeError(
            "MODEL_NAME is required. Set it to a Hugging Face repo id, "
            "e.g. openai/gpt-oss-20b."
        )

    cmd = [
        "tokenspeed",
        "serve",
        MODEL_NAME,
        "--host",
        SERVER_HOST,
        "--port",
        str(SERVER_PORT),
        "--download-dir",
        os.path.join(BASE_PATH, "huggingface-cache"),
    ]

    for env_key, flag in _VALUE_FLAGS.items():
        value = os.getenv(env_key, "").strip()
        if value:
            cmd.extend([flag, value])

    for env_key, flag in _BOOL_FLAGS.items():
        if _truthy(os.getenv(env_key, "")):
            cmd.append(flag)

    prefix_caching = os.getenv(_PREFIX_CACHING_ENV, "").strip()
    if prefix_caching:
        cmd.append(
            "--enable-prefix-caching" if _truthy(prefix_caching) else "--no-enable-prefix-caching"
        )

    # TokenSpeed's KV-store host tier pins host RAM at 2x the device KV pool
    # (hundreds of GB) during startup — far too slow and OOM-prone for
    # serverless cold starts. Disabled unless the user opts back in.
    if not _truthy(os.getenv("ENABLE_KVSTORE", "")):
        cmd.append("--disable-kvstore")

    extra = os.getenv("TOKENSPEED_EXTRA_ARGS", "").strip()
    if extra:
        cmd.extend(shlex.split(extra))

    return cmd


def runtime_env() -> dict:
    """Environment for the server subprocess (HF cache on the volume)."""
    env = os.environ.copy()
    cache_dir = os.path.join(BASE_PATH, "huggingface-cache")
    env.setdefault("HF_HOME", cache_dir)
    return env
